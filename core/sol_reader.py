"""
Flash SharedObject (.sol) Reader for Flash Player Game Assistant.
Reads Flash Local Shared Objects (equivalent to Flash cookies)
to extract saved game variables (scores, levels, HP, inventory, etc.).

SOL files use AMF (Action Message Format) encoding.
Location: %APPDATA%/Macromedia/Flash Player/#SharedObjects/<hash>/
"""

import os
import struct
import glob
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from utils.logger import get_logger

logger = get_logger("SOLReader")

# AMF0 Type markers
AMF0_NUMBER = 0x00
AMF0_BOOLEAN = 0x01
AMF0_STRING = 0x02
AMF0_OBJECT = 0x03
AMF0_NULL = 0x05
AMF0_UNDEFINED = 0x06
AMF0_REFERENCE = 0x07
AMF0_ECMA_ARRAY = 0x08
AMF0_OBJECT_END = 0x09
AMF0_STRICT_ARRAY = 0x0A
AMF0_DATE = 0x0B
AMF0_LONG_STRING = 0x0C
AMF0_XML = 0x0F
AMF0_TYPED_OBJECT = 0x10
AMF0_AMF3 = 0x11

# AMF3 Type markers
AMF3_UNDEFINED = 0x00
AMF3_NULL = 0x01
AMF3_FALSE = 0x02
AMF3_TRUE = 0x03
AMF3_INTEGER = 0x04
AMF3_DOUBLE = 0x05
AMF3_STRING = 0x06
AMF3_XML_DOC = 0x07
AMF3_DATE = 0x08
AMF3_ARRAY = 0x09
AMF3_OBJECT = 0x0A
AMF3_XML = 0x0B
AMF3_BYTE_ARRAY = 0x0C

# SOL file magic bytes
SOL_MAGIC = b'\x00\xbf'
SOL_MARKER = b'TCSO\x00\x04\x00\x00\x00\x00'


@dataclass
class SOLFile:
    """Parsed SharedObject file."""
    filepath: str
    name: str
    amf_version: int  # 0 or 3
    variables: Dict[str, Any] = field(default_factory=dict)
    last_modified: Optional[datetime] = None
    file_size: int = 0

    def get(self, key: str, default: Any = None) -> Any:
        """Get a variable value by key."""
        return self.variables.get(key, default)

    def keys(self) -> list:
        """Get all variable names."""
        return list(self.variables.keys())

    def __repr__(self) -> str:
        return (
            f"SOLFile(name='{self.name}', "
            f"variables={len(self.variables)}, "
            f"amf_version={self.amf_version})"
        )


class AMFDecoder:
    """
    Decodes AMF0 and AMF3 encoded data from SharedObject files.
    Supports all common data types used in Flash games.
    """

    def __init__(self, data: bytes):
        self._data = data
        self._pos = 0
        self._string_refs: List[str] = []  # AMF3 string reference table
        self._object_refs: List[Any] = []  # AMF3 object reference table

    @property
    def remaining(self) -> int:
        return len(self._data) - self._pos

    def _read(self, n: int) -> bytes:
        """Read n bytes and advance position."""
        if self._pos + n > len(self._data):
            raise ValueError(
                f"Read past end: pos={self._pos}, need={n}, "
                f"have={len(self._data)}"
            )
        result = self._data[self._pos:self._pos + n]
        self._pos += n
        return result

    def _read_u8(self) -> int:
        return struct.unpack(">B", self._read(1))[0]

    def _read_u16(self) -> int:
        return struct.unpack(">H", self._read(2))[0]

    def _read_u32(self) -> int:
        return struct.unpack(">I", self._read(4))[0]

    def _read_double(self) -> float:
        return struct.unpack(">d", self._read(8))[0]

    def _read_utf8(self) -> str:
        """Read AMF0 UTF-8 string (2-byte length prefix)."""
        length = self._read_u16()
        if length == 0:
            return ""
        return self._read(length).decode("utf-8", errors="replace")

    def _read_utf8_long(self) -> str:
        """Read AMF0 long UTF-8 string (4-byte length prefix)."""
        length = self._read_u32()
        if length == 0:
            return ""
        return self._read(length).decode("utf-8", errors="replace")

    # ── AMF0 Decoding ────────────────────────────────────────────

    def read_amf0_value(self) -> Any:
        """Read a single AMF0 value."""
        marker = self._read_u8()

        if marker == AMF0_NUMBER:
            return self._read_double()

        elif marker == AMF0_BOOLEAN:
            return self._read_u8() != 0

        elif marker == AMF0_STRING:
            return self._read_utf8()

        elif marker == AMF0_OBJECT:
            return self._read_amf0_object()

        elif marker == AMF0_NULL:
            return None

        elif marker == AMF0_UNDEFINED:
            return None

        elif marker == AMF0_ECMA_ARRAY:
            # Associative array (like a dict)
            count = self._read_u32()  # Approximate count
            return self._read_amf0_object()  # Same as object

        elif marker == AMF0_STRICT_ARRAY:
            count = self._read_u32()
            return [self.read_amf0_value() for _ in range(count)]

        elif marker == AMF0_DATE:
            timestamp = self._read_double()
            _timezone = self._read_u16()  # Timezone offset (unused)
            try:
                return datetime.fromtimestamp(timestamp / 1000.0)
            except (OSError, ValueError):
                return timestamp

        elif marker == AMF0_LONG_STRING:
            return self._read_utf8_long()

        elif marker == AMF0_TYPED_OBJECT:
            class_name = self._read_utf8()
            obj = self._read_amf0_object()
            obj["__class__"] = class_name
            return obj

        elif marker == AMF0_AMF3:
            # Switch to AMF3 decoding
            return self.read_amf3_value()

        elif marker == AMF0_REFERENCE:
            ref_index = self._read_u16()
            return f"<ref:{ref_index}>"

        else:
            logger.warning("Unknown AMF0 marker: 0x%02X at pos %d",
                           marker, self._pos - 1)
            return f"<unknown:0x{marker:02X}>"

    def _read_amf0_object(self) -> Dict[str, Any]:
        """Read AMF0 object (key-value pairs until object-end marker)."""
        obj = {}
        while True:
            key = self._read_utf8()
            if self.remaining < 1:
                break
            peek = self._data[self._pos]
            if key == "" and peek == AMF0_OBJECT_END:
                self._pos += 1  # Skip end marker
                break
            obj[key] = self.read_amf0_value()
        return obj

    # ── AMF3 Decoding ────────────────────────────────────────────

    def _read_amf3_u29(self) -> int:
        """Read AMF3 variable-length unsigned 29-bit integer."""
        result = 0
        for i in range(4):
            byte = self._read_u8()
            if i < 3:
                result = (result << 7) | (byte & 0x7F)
                if not (byte & 0x80):
                    return result
            else:
                result = (result << 8) | byte
        return result

    def _read_amf3_string(self) -> str:
        """Read AMF3 string with reference handling."""
        ref = self._read_amf3_u29()
        if ref & 1 == 0:
            # Reference to previous string
            index = ref >> 1
            if index < len(self._string_refs):
                return self._string_refs[index]
            return ""

        # Inline string
        length = ref >> 1
        if length == 0:
            return ""
        s = self._read(length).decode("utf-8", errors="replace")
        self._string_refs.append(s)
        return s

    def read_amf3_value(self) -> Any:
        """Read a single AMF3 value."""
        marker = self._read_u8()

        if marker == AMF3_UNDEFINED:
            return None
        elif marker == AMF3_NULL:
            return None
        elif marker == AMF3_FALSE:
            return False
        elif marker == AMF3_TRUE:
            return True

        elif marker == AMF3_INTEGER:
            val = self._read_amf3_u29()
            # Sign-extend if needed (29-bit signed)
            if val & 0x10000000:
                val -= 0x20000000
            return val

        elif marker == AMF3_DOUBLE:
            return self._read_double()

        elif marker == AMF3_STRING:
            return self._read_amf3_string()

        elif marker == AMF3_ARRAY:
            ref = self._read_amf3_u29()
            if ref & 1 == 0:
                index = ref >> 1
                if index < len(self._object_refs):
                    return self._object_refs[index]
                return []

            count = ref >> 1
            result = {}

            # Read associative portion (string keys)
            while True:
                key = self._read_amf3_string()
                if key == "":
                    break
                result[key] = self.read_amf3_value()

            # Read dense portion (integer indices)
            dense = [self.read_amf3_value() for _ in range(count)]

            if result:
                # Mixed array: merge dense values with associative
                for i, v in enumerate(dense):
                    result[str(i)] = v
                self._object_refs.append(result)
                return result
            else:
                self._object_refs.append(dense)
                return dense

        elif marker == AMF3_OBJECT:
            return self._read_amf3_object()

        elif marker == AMF3_DATE:
            ref = self._read_amf3_u29()
            timestamp = self._read_double()
            try:
                return datetime.fromtimestamp(timestamp / 1000.0)
            except (OSError, ValueError):
                return timestamp

        elif marker == AMF3_BYTE_ARRAY:
            ref = self._read_amf3_u29()
            length = ref >> 1
            return self._read(length)

        elif marker in (AMF3_XML_DOC, AMF3_XML):
            ref = self._read_amf3_u29()
            length = ref >> 1
            return self._read(length).decode("utf-8", errors="replace")

        else:
            logger.warning("Unknown AMF3 marker: 0x%02X at pos %d",
                           marker, self._pos - 1)
            return f"<unknown:0x{marker:02X}>"

    def _read_amf3_object(self) -> Dict[str, Any]:
        """Read AMF3 object including traits."""
        ref = self._read_amf3_u29()

        if ref & 1 == 0:
            index = ref >> 1
            if index < len(self._object_refs):
                return self._object_refs[index]
            return {}

        # Read traits
        traits_ref = ref >> 1
        is_externalizable = bool(traits_ref & 1)
        is_dynamic = bool(traits_ref & 2)
        member_count = traits_ref >> 2

        class_name = self._read_amf3_string()

        obj = {}
        if class_name:
            obj["__class__"] = class_name

        self._object_refs.append(obj)

        if is_externalizable:
            # Externalized objects store their own data
            obj["__externalized__"] = True
            return obj

        # Read sealed member names
        member_names = [self._read_amf3_string() for _ in range(member_count)]

        # Read sealed member values
        for name in member_names:
            obj[name] = self.read_amf3_value()

        # Read dynamic members
        if is_dynamic:
            while True:
                key = self._read_amf3_string()
                if key == "":
                    break
                obj[key] = self.read_amf3_value()

        return obj


class SOLReader:
    """
    Reads and parses Flash SharedObject (.sol) files.
    These files contain saved game variables.

    Usage:
        reader = SOLReader()

        # Find all .sol files
        sol_files = reader.find_sol_files()

        # Parse a specific .sol file
        sol = reader.parse("path/to/file.sol")
        print(sol.variables)

        # Watch for changes
        reader.watch_file("path/to/file.sol", callback)
    """

    # Default SharedObject directories
    SOL_DIRS = [
        os.path.expandvars(
            r"%APPDATA%\Macromedia\Flash Player\#SharedObjects"
        ),
        os.path.expandvars(
            r"%APPDATA%\Macromedia\Flash Player"
            r"\macromedia.com\support\flashplayer\sys"
        ),
        os.path.expandvars(
            r"%APPDATA%\Adobe\Flash Player\#SharedObjects"
        ),
    ]

    def __init__(self):
        self._watched_files: Dict[str, float] = {}  # path -> last_mtime
        logger.info("SOLReader initialized.")

    def find_sol_files(
        self, extra_dirs: Optional[List[str]] = None
    ) -> List[str]:
        """
        Find all .sol files on the system.

        Args:
            extra_dirs: Additional directories to search.

        Returns:
            List of absolute paths to .sol files.
        """
        search_dirs = list(self.SOL_DIRS)
        if extra_dirs:
            search_dirs.extend(extra_dirs)

        found = []
        for base_dir in search_dirs:
            if not os.path.exists(base_dir):
                continue
            # Recursive search for .sol files
            pattern = os.path.join(base_dir, "**", "*.sol")
            matches = glob.glob(pattern, recursive=True)
            found.extend(matches)

        # Remove duplicates
        found = list(set(found))
        logger.info("Found %d .sol files.", len(found))
        return sorted(found)

    def parse(self, filepath: str) -> Optional[SOLFile]:
        """
        Parse a .sol file and extract all variables.

        Args:
            filepath: Path to the .sol file.

        Returns:
            SOLFile with parsed variables, or None on failure.
        """
        if not os.path.exists(filepath):
            logger.error("SOL file not found: %s", filepath)
            return None

        try:
            with open(filepath, "rb") as f:
                data = f.read()
        except OSError as e:
            logger.error("Failed to read SOL file: %s", e)
            return None

        try:
            return self._parse_sol_data(data, filepath)
        except Exception as e:
            logger.error("Failed to parse SOL file '%s': %s", filepath, e)
            return None

    def _parse_sol_data(self, data: bytes, filepath: str) -> SOLFile:
        """Internal: Parse raw SOL file data."""
        pos = 0

        # Magic bytes: 0x00 0xBF
        if data[0:2] != SOL_MAGIC:
            raise ValueError(f"Invalid SOL magic: {data[0:2].hex()}")
        pos = 2

        # Data length (4 bytes, big-endian)
        data_length = struct.unpack(">I", data[pos:pos + 4])[0]
        pos += 4

        # "TCSO" marker + padding
        if data[pos:pos + 4] != b'TCSO':
            raise ValueError("Missing TCSO marker")
        pos += 10  # Skip TCSO + 6 bytes padding

        # SharedObject name (UTF-8 with 2-byte length)
        name_len = struct.unpack(">H", data[pos:pos + 2])[0]
        pos += 2
        so_name = data[pos:pos + name_len].decode("utf-8", errors="replace")
        pos += name_len

        # AMF version (4 bytes)
        amf_version = struct.unpack(">I", data[pos:pos + 4])[0]
        pos += 4

        # Parse variables
        decoder = AMFDecoder(data[pos:])
        variables = {}

        while decoder.remaining > 1:
            try:
                if amf_version == 3:
                    # AMF3: name then value
                    name = decoder._read_utf8()  # AMF0-style name
                    if not name and decoder.remaining <= 1:
                        break
                    value = decoder.read_amf0_value()
                else:
                    # AMF0: name then value then padding byte
                    name = decoder._read_utf8()
                    if not name and decoder.remaining <= 1:
                        break
                    value = decoder.read_amf0_value()

                if name:
                    variables[name] = value
                    logger.debug("  Variable: %s = %s", name, repr(value)[:100])

                # Skip padding byte after each variable (if present)
                if decoder.remaining > 0:
                    peek = decoder._data[decoder._pos]
                    if peek == 0x00:
                        decoder._pos += 1
            except Exception as e:
                logger.debug("Parse stopped: %s (this is normal at EOF)", e)
                break

        # Get file metadata
        stat = os.stat(filepath)
        last_modified = datetime.fromtimestamp(stat.st_mtime)

        sol = SOLFile(
            filepath=filepath,
            name=so_name,
            amf_version=amf_version,
            variables=variables,
            last_modified=last_modified,
            file_size=len(data),
        )

        logger.info(
            "Parsed SOL: '%s' [%d variables, AMF%d, %d bytes]",
            so_name, len(variables), amf_version, len(data),
        )
        return sol

    def check_changes(self, filepath: str) -> Optional[SOLFile]:
        """
        Check if a .sol file has been modified since last read.
        Returns parsed SOLFile if modified, None if unchanged.
        """
        if not os.path.exists(filepath):
            return None

        mtime = os.path.getmtime(filepath)
        last_mtime = self._watched_files.get(filepath, 0)

        if mtime > last_mtime:
            self._watched_files[filepath] = mtime
            return self.parse(filepath)
        return None

    @staticmethod
    def format_variables(variables: Dict[str, Any],
                         indent: int = 0) -> str:
        """Format variables dict into readable string."""
        lines = []
        prefix = "  " * indent

        for key, value in variables.items():
            if isinstance(value, dict):
                lines.append(f"{prefix}{key}: {{")
                lines.append(
                    SOLReader.format_variables(value, indent + 1)
                )
                lines.append(f"{prefix}}}")
            elif isinstance(value, list):
                lines.append(f"{prefix}{key}: [{len(value)} items]")
                for i, item in enumerate(value[:10]):  # Show first 10
                    lines.append(f"{prefix}  [{i}]: {repr(item)}")
                if len(value) > 10:
                    lines.append(f"{prefix}  ... +{len(value) - 10} more")
            elif isinstance(value, bytes):
                lines.append(
                    f"{prefix}{key}: <bytes:{len(value)}>"
                )
            else:
                lines.append(f"{prefix}{key}: {repr(value)}")

        return "\n".join(lines)
