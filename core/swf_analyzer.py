"""
SWF File Analyzer for Flash Player Game Assistant.
Parses SWF file structure to extract ActionScript class names,
variable names, function names, and embedded assets.

Supports:
- Local .swf files
- Download SWF from URL
- Find cached SWF files from Flash Player / browser cache

References:
  - SWF File Format Specification (Adobe)
  - AVM2 Overview (Adobe)
"""

import glob
import os
import struct
import tempfile
import zlib
import lzma
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.request import urlopen, Request
from urllib.error import URLError

from utils.logger import get_logger

logger = get_logger("SWFAnalyzer")

# SWF Tag IDs (commonly used)
TAG_END = 0
TAG_SHOW_FRAME = 1
TAG_DEFINE_SHAPE = 2
TAG_PLACE_OBJECT = 4
TAG_REMOVE_OBJECT = 5
TAG_DEFINE_BITS = 6
TAG_DEFINE_BUTTON = 7
TAG_SET_BACKGROUND_COLOR = 9
TAG_DEFINE_TEXT = 11
TAG_DO_ACTION = 12  # ActionScript 1/2 bytecode
TAG_DEFINE_SOUND = 14
TAG_DEFINE_SPRITE = 39
TAG_FRAME_LABEL = 43
TAG_DEFINE_FONT2 = 48
TAG_EXPORT_ASSETS = 56
TAG_DO_INIT_ACTION = 59  # ActionScript 1/2 init
TAG_DEFINE_VIDEO_STREAM = 60
TAG_FILE_ATTRIBUTES = 69
TAG_PLACE_OBJECT3 = 70
TAG_METADATA = 77
TAG_DO_ABC = 82  # ActionScript 3 bytecode (AVM2)
TAG_SYMBOL_CLASS = 76  # Maps symbols to AS3 classes
TAG_DEFINE_BINARY_DATA = 87
TAG_DEFINE_SCENE_AND_FRAME_LABEL_DATA = 86
TAG_ENABLE_DEBUGGER = 58
TAG_ENABLE_DEBUGGER2 = 64

# Common ActionScript 2 bytecodes
AS2_PUSH = 0x96
AS2_GET_VARIABLE = 0x1C
AS2_SET_VARIABLE = 0x1D
AS2_GET_MEMBER = 0x4E
AS2_SET_MEMBER = 0x4F
AS2_DEFINE_FUNCTION = 0x9B
AS2_DEFINE_FUNCTION2 = 0x8E
AS2_CONSTANT_POOL = 0x88


@dataclass
class SWFHeader:
    """SWF file header information."""
    signature: str          # "FWS", "CWS", or "ZWS"
    version: int            # Flash version
    file_length: int        # Uncompressed file length
    compression: str        # "none", "zlib", "lzma"
    frame_width: int        # Stage width in twips ÷ 20 = pixels
    frame_height: int       # Stage height in twips ÷ 20 = pixels
    frame_rate: float       # Frames per second
    frame_count: int        # Total frames


@dataclass
class SWFTag:
    """A single SWF tag."""
    tag_id: int
    tag_name: str
    offset: int             # Byte offset in the file
    length: int             # Tag data length
    data: bytes = b""       # Raw tag data


@dataclass
class ActionScriptInfo:
    """Extracted ActionScript information."""
    classes: List[str] = field(default_factory=list)
    methods: List[str] = field(default_factory=list)
    variables: List[str] = field(default_factory=list)
    constants: List[str] = field(default_factory=list)
    namespaces: List[str] = field(default_factory=list)
    frame_labels: List[str] = field(default_factory=list)
    exported_symbols: Dict[int, str] = field(default_factory=dict)
    metadata: str = ""


@dataclass
class SWFAnalysis:
    """Complete analysis result of a SWF file."""
    filepath: str
    header: SWFHeader
    tags: List[SWFTag]
    actionscript: ActionScriptInfo
    asset_count: int = 0
    is_as3: bool = False  # ActionScript 3 or 2

    def __repr__(self) -> str:
        return (
            f"SWFAnalysis(file='{os.path.basename(self.filepath)}', "
            f"v{self.header.version}, "
            f"{'AS3' if self.is_as3 else 'AS2'}, "
            f"{len(self.tags)} tags, "
            f"{len(self.actionscript.classes)} classes, "
            f"{len(self.actionscript.variables)} vars)"
        )


# Tag name lookup
TAG_NAMES = {
    0: "End", 1: "ShowFrame", 2: "DefineShape",
    4: "PlaceObject", 5: "RemoveObject", 6: "DefineBits",
    7: "DefineButton", 9: "SetBackgroundColor",
    11: "DefineText", 12: "DoAction", 14: "DefineSound",
    20: "DefineBitsLossless", 21: "DefineBitsJPEG2",
    22: "DefineShape2", 26: "PlaceObject2",
    32: "DefineShape3", 33: "DefineText2",
    34: "DefineButton2", 35: "DefineBitsJPEG3",
    36: "DefineBitsLossless2", 37: "DefineEditText",
    39: "DefineSprite", 43: "FrameLabel",
    46: "DefineMorphShape", 48: "DefineFont2",
    56: "ExportAssets", 58: "EnableDebugger",
    59: "DoInitAction", 60: "DefineVideoStream",
    64: "EnableDebugger2", 65: "ScriptLimits",
    69: "FileAttributes", 70: "PlaceObject3",
    73: "DefineFontAlignZones", 74: "CSMTextSettings",
    75: "DefineFont3", 76: "SymbolClass",
    77: "Metadata", 78: "DefineScalingGrid",
    82: "DoABC", 83: "DefineShape4",
    84: "DefineMorphShape2", 86: "DefineSceneData",
    87: "DefineBinaryData", 88: "DefineFontName",
    91: "DefineFont4",
}


class SWFAnalyzer:
    """
    Parses and analyzes SWF (Shockwave Flash) files.

    Extracts:
    - File metadata (version, dimensions, frame rate)
    - ActionScript class/method/variable names
    - Frame labels and exported symbols
    - Asset information

    Supports local files, URLs, and finding cached SWF files.

    Usage:
        analyzer = SWFAnalyzer()

        # From local file
        result = analyzer.analyze("game.swf")

        # From URL
        result = analyzer.analyze_url("http://example.com/game.swf")

        # Find cached SWFs
        cached = analyzer.find_cached_swfs()
    """

    # SWF magic bytes for detecting SWF files in cache
    SWF_SIGNATURES = {b"FWS", b"CWS", b"ZWS"}

    # Common Flash Player and browser cache directories
    CACHE_DIRS = [
        os.path.expandvars(r"%APPDATA%\Macromedia\Flash Player"),
        os.path.expandvars(r"%LOCALAPPDATA%\Macromedia\Flash Player"),
        os.path.expandvars(r"%TEMP%"),
        # Chrome cache
        os.path.expandvars(
            r"%LOCALAPPDATA%\Google\Chrome\User Data\Default\Cache"
        ),
        # Firefox cache
        os.path.expandvars(
            r"%LOCALAPPDATA%\Mozilla\Firefox\Profiles"
        ),
        # Edge cache
        os.path.expandvars(
            r"%LOCALAPPDATA%\Microsoft\Edge\User Data\Default\Cache"
        ),
    ]

    def download_swf(
        self,
        url: str,
        save_path: Optional[str] = None,
        timeout: int = 30,
    ) -> Optional[str]:
        """
        Download a SWF file from a URL.

        Args:
            url: URL to the .swf file.
            save_path: Where to save. If None, saves to temp directory.
            timeout: Download timeout in seconds.

        Returns:
            Path to downloaded file, or None on failure.
        """
        try:
            logger.info("Downloading SWF from: %s", url)

            req = Request(url, headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36"
                ),
            })

            with urlopen(req, timeout=timeout) as response:
                data = response.read()

            # Verify it's actually a SWF file
            if len(data) < 8:
                logger.error("Downloaded file too small (%d bytes)", len(data))
                return None

            sig = data[0:3]
            if sig not in self.SWF_SIGNATURES:
                logger.error(
                    "Downloaded file is not a SWF (signature: %s)",
                    sig.hex(),
                )
                return None

            # Determine save path
            if not save_path:
                # Extract filename from URL or generate one
                from urllib.parse import urlparse
                parsed = urlparse(url)
                filename = os.path.basename(parsed.path)
                if not filename.endswith(".swf"):
                    filename = "downloaded_game.swf"

                save_dir = os.path.join(
                    os.path.dirname(os.path.dirname(__file__)),
                    "downloads",
                )
                os.makedirs(save_dir, exist_ok=True)
                save_path = os.path.join(save_dir, filename)

            with open(save_path, "wb") as f:
                f.write(data)

            size_kb = len(data) / 1024
            logger.info(
                "SWF downloaded: %s (%.1f KB)",
                save_path, size_kb,
            )
            return save_path

        except URLError as e:
            logger.error("Download failed: %s", e)
            return None
        except OSError as e:
            logger.error("Save failed: %s", e)
            return None

    def analyze_url(
        self, url: str, timeout: int = 30
    ) -> Optional["SWFAnalysis"]:
        """
        Download and analyze a SWF from URL in one step.

        Args:
            url: URL to the .swf file.
            timeout: Download timeout.

        Returns:
            SWFAnalysis or None on failure.
        """
        filepath = self.download_swf(url, timeout=timeout)
        if filepath:
            return self.analyze(filepath)
        return None

    def find_cached_swfs(
        self,
        extra_dirs: Optional[List[str]] = None,
        min_size: int = 1024,
    ) -> List[dict]:
        """
        Search Flash Player and browser cache for SWF files.

        Args:
            extra_dirs: Additional directories to search.
            min_size: Minimum file size (filter tiny files).

        Returns:
            List of dicts with 'path', 'size', 'modified' for each SWF found.
        """
        search_dirs = list(self.CACHE_DIRS)
        if extra_dirs:
            search_dirs.extend(extra_dirs)

        found = []
        checked = set()

        for base_dir in search_dirs:
            if not os.path.exists(base_dir):
                continue

            # Search for .swf files by extension
            for pattern in ("**/*.swf", "**/*.SWF"):
                try:
                    for path in glob.glob(
                        os.path.join(base_dir, pattern), recursive=True
                    ):
                        if path in checked:
                            continue
                        checked.add(path)

                        try:
                            size = os.path.getsize(path)
                            if size < min_size:
                                continue

                            # Verify it's actually a SWF
                            with open(path, "rb") as f:
                                sig = f.read(3)
                            if sig in self.SWF_SIGNATURES:
                                stat = os.stat(path)
                                found.append({
                                    "path": path,
                                    "size": size,
                                    "size_str": self._format_size(size),
                                    "modified": stat.st_mtime,
                                    "filename": os.path.basename(path),
                                })
                        except OSError:
                            continue
                except Exception:
                    continue

            # Also scan files without .swf extension (browser cache)
            # by checking file headers
            try:
                for entry in os.scandir(base_dir):
                    if not entry.is_file() or entry.path in checked:
                        continue
                    checked.add(entry.path)

                    try:
                        if entry.stat().st_size < min_size:
                            continue

                        with open(entry.path, "rb") as f:
                            sig = f.read(3)
                        if sig in self.SWF_SIGNATURES:
                            size = entry.stat().st_size
                            found.append({
                                "path": entry.path,
                                "size": size,
                                "size_str": self._format_size(size),
                                "modified": entry.stat().st_mtime,
                                "filename": entry.name,
                            })
                    except OSError:
                        continue
            except (PermissionError, OSError):
                continue

        # Sort by modification time (newest first)
        found.sort(key=lambda x: x["modified"], reverse=True)

        logger.info("Found %d cached SWF files.", len(found))
        return found

    @staticmethod
    def _format_size(size_bytes: int) -> str:
        """Format file size to human-readable string."""
        if size_bytes >= 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.1f} MB"
        elif size_bytes >= 1024:
            return f"{size_bytes / 1024:.1f} KB"
        return f"{size_bytes} B"

    def analyze(self, filepath: str) -> Optional[SWFAnalysis]:
        """
        Analyze a SWF file completely.

        Args:
            filepath: Path to the .swf file.

        Returns:
            SWFAnalysis with all extracted information.
        """
        if not os.path.exists(filepath):
            logger.error("SWF file not found: %s", filepath)
            return None

        try:
            with open(filepath, "rb") as f:
                raw_data = f.read()
        except OSError as e:
            logger.error("Failed to read SWF: %s", e)
            return None

        try:
            # Parse header and decompress
            header, data = self._parse_header(raw_data)
            logger.info(
                "SWF: v%d, %s, %dx%d, %.1f fps, %d frames",
                header.version, header.compression,
                header.frame_width, header.frame_height,
                header.frame_rate, header.frame_count,
            )

            # Parse tags
            tags = self._parse_tags(data)
            logger.info("Parsed %d tags from SWF.", len(tags))

            # Check if AS3
            is_as3 = any(t.tag_id == TAG_DO_ABC for t in tags)

            # Extract ActionScript info
            as_info = self._extract_actionscript(tags, is_as3)

            # Count assets
            asset_tags = {2, 22, 32, 83, 6, 21, 35, 20, 36, 14, 39}
            asset_count = sum(1 for t in tags if t.tag_id in asset_tags)

            analysis = SWFAnalysis(
                filepath=filepath,
                header=header,
                tags=tags,
                actionscript=as_info,
                asset_count=asset_count,
                is_as3=is_as3,
            )

            logger.info(
                "Analysis complete: %s [%d classes, %d methods, "
                "%d variables, %d constants]",
                "AS3" if is_as3 else "AS2",
                len(as_info.classes), len(as_info.methods),
                len(as_info.variables), len(as_info.constants),
            )

            return analysis

        except Exception as e:
            logger.error("Failed to analyze SWF '%s': %s", filepath, e)
            return None

    def _parse_header(self, data: bytes) -> Tuple[SWFHeader, bytes]:
        """Parse SWF header and decompress if needed."""
        if len(data) < 8:
            raise ValueError("File too small to be a valid SWF")

        # Signature (3 bytes)
        sig = data[0:3].decode("ascii", errors="replace")
        if sig not in ("FWS", "CWS", "ZWS"):
            raise ValueError(f"Invalid SWF signature: {sig}")

        # Version (1 byte)
        version = data[3]

        # File length (4 bytes, little-endian) — uncompressed
        file_length = struct.unpack("<I", data[4:8])[0]

        # Determine compression
        if sig == "FWS":
            compression = "none"
            body = data[8:]
        elif sig == "CWS":
            compression = "zlib"
            body = zlib.decompress(data[8:])
        elif sig == "ZWS":
            compression = "lzma"
            # LZMA compressed SWF has specific format
            # Skip 4-byte compressed length, then LZMA data
            compressed_len = struct.unpack("<I", data[8:12])[0]
            # Build proper LZMA header
            lzma_props = data[12:17]  # 5 bytes LZMA properties
            lzma_data = data[17:]
            # Reconstruct with uncompressed size
            uncompressed_size = file_length - 8
            lzma_header = (
                lzma_props
                + struct.pack("<Q", uncompressed_size)
            )
            body = lzma.decompress(lzma_header + lzma_data)
        else:
            raise ValueError(f"Unknown compression: {sig}")

        # Parse RECT (frame size) from body
        rect_data = body
        pos = 0

        # RECT format: Nbits (5 bits), then 4×Nbits values
        first_byte = rect_data[0]
        nbits = (first_byte >> 3) & 0x1F
        total_bits = 5 + nbits * 4
        total_bytes = (total_bits + 7) // 8

        # Read RECT values using bit-level parsing
        rect_bits = int.from_bytes(rect_data[0:total_bytes], "big")
        bit_offset = total_bytes * 8 - 5  # Skip Nbits field

        def read_bits(count):
            nonlocal bit_offset
            bit_offset -= count
            mask = (1 << count) - 1
            val = (rect_bits >> bit_offset) & mask
            # Sign extend
            if val & (1 << (count - 1)):
                val -= (1 << count)
            return val

        xmin = read_bits(nbits)
        xmax = read_bits(nbits)
        ymin = read_bits(nbits)
        ymax = read_bits(nbits)

        pos = total_bytes

        # Frame rate (FIXED8: 8.8 format, 2 bytes little-endian)
        frame_rate_raw = struct.unpack("<H", rect_data[pos:pos + 2])[0]
        frame_rate = frame_rate_raw / 256.0
        pos += 2

        # Frame count (2 bytes)
        frame_count = struct.unpack("<H", rect_data[pos:pos + 2])[0]
        pos += 2

        header = SWFHeader(
            signature=sig,
            version=version,
            file_length=file_length,
            compression=compression,
            frame_width=xmax // 20,   # Convert twips to pixels
            frame_height=ymax // 20,
            frame_rate=frame_rate,
            frame_count=frame_count,
        )

        # Return body after header fields
        return header, rect_data[pos:]

    def _parse_tags(self, data: bytes) -> List[SWFTag]:
        """Parse all tags from SWF body data."""
        tags = []
        pos = 0

        while pos < len(data) - 2:
            try:
                # Tag header: type and length packed in 2 bytes
                tag_code_and_length = struct.unpack(
                    "<H", data[pos:pos + 2]
                )[0]
                pos += 2

                tag_id = tag_code_and_length >> 6
                tag_length = tag_code_and_length & 0x3F

                # Long tag format
                if tag_length == 0x3F:
                    if pos + 4 > len(data):
                        break
                    tag_length = struct.unpack("<I", data[pos:pos + 4])[0]
                    pos += 4

                # Safety: don't read past end
                if pos + tag_length > len(data):
                    tag_length = len(data) - pos

                tag_data = data[pos:pos + tag_length]
                pos += tag_length

                tag_name = TAG_NAMES.get(tag_id, f"Unknown_{tag_id}")

                tag = SWFTag(
                    tag_id=tag_id,
                    tag_name=tag_name,
                    offset=pos - tag_length,
                    length=tag_length,
                    data=tag_data,
                )
                tags.append(tag)

                # End tag
                if tag_id == TAG_END:
                    break

            except (struct.error, IndexError):
                break

        return tags

    def _extract_actionscript(
        self, tags: List[SWFTag], is_as3: bool
    ) -> ActionScriptInfo:
        """Extract ActionScript information from tags."""
        info = ActionScriptInfo()

        for tag in tags:
            if tag.tag_id == TAG_FRAME_LABEL:
                label = self._read_string_at(tag.data, 0)
                if label:
                    info.frame_labels.append(label)

            elif tag.tag_id == TAG_METADATA:
                info.metadata = tag.data.decode("utf-8", errors="replace")

            elif tag.tag_id == TAG_SYMBOL_CLASS:
                self._parse_symbol_class(tag.data, info)

            elif tag.tag_id == TAG_EXPORT_ASSETS:
                self._parse_export_assets(tag.data, info)

            elif tag.tag_id == TAG_DO_ABC:
                self._parse_do_abc(tag.data, info)

            elif tag.tag_id == TAG_DO_ACTION:
                self._parse_do_action(tag.data, info)

            elif tag.tag_id == TAG_DO_INIT_ACTION:
                # Skip sprite ID (2 bytes), then same as DoAction
                if len(tag.data) > 2:
                    self._parse_do_action(tag.data[2:], info)

        # Deduplicate
        info.classes = sorted(set(info.classes))
        info.methods = sorted(set(info.methods))
        info.variables = sorted(set(info.variables))
        info.constants = sorted(set(info.constants))
        info.namespaces = sorted(set(info.namespaces))
        info.frame_labels = sorted(set(info.frame_labels))

        return info

    def _parse_symbol_class(
        self, data: bytes, info: ActionScriptInfo
    ) -> None:
        """Parse SymbolClass tag to get class-symbol mappings."""
        if len(data) < 2:
            return

        pos = 0
        count = struct.unpack("<H", data[pos:pos + 2])[0]
        pos += 2

        for _ in range(count):
            if pos + 2 > len(data):
                break
            tag_id = struct.unpack("<H", data[pos:pos + 2])[0]
            pos += 2

            name = self._read_string_at(data, pos)
            if name:
                pos += len(name) + 1  # +1 for null terminator
                info.exported_symbols[tag_id] = name
                # Class names often contain package path
                if "." in name:
                    info.classes.append(name)
                    # Extract just the class name
                    parts = name.split(".")
                    info.namespaces.append(".".join(parts[:-1]))
                else:
                    info.classes.append(name)
            else:
                pos += 1

    def _parse_export_assets(
        self, data: bytes, info: ActionScriptInfo
    ) -> None:
        """Parse ExportAssets tag."""
        if len(data) < 2:
            return

        pos = 0
        count = struct.unpack("<H", data[pos:pos + 2])[0]
        pos += 2

        for _ in range(count):
            if pos + 2 > len(data):
                break
            tag_id = struct.unpack("<H", data[pos:pos + 2])[0]
            pos += 2

            name = self._read_string_at(data, pos)
            if name:
                pos += len(name) + 1
                info.exported_symbols[tag_id] = name

    def _parse_do_abc(self, data: bytes, info: ActionScriptInfo) -> None:
        """
        Parse DoABC tag (ActionScript 3 bytecode).
        Extracts string constants from the ABC constant pool.
        """
        if len(data) < 4:
            return

        pos = 0
        # Flags (4 bytes)
        _flags = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4

        # Name (null-terminated string)
        name = self._read_string_at(data, pos)
        if name:
            pos += len(name) + 1
        else:
            pos += 1

        # ABC data starts here
        abc_data = data[pos:]
        self._parse_abc_constant_pool(abc_data, info)

    def _parse_abc_constant_pool(
        self, data: bytes, info: ActionScriptInfo
    ) -> None:
        """
        Parse AVM2 ABC constant pool to extract strings.
        This is where class names, method names, and variable names live.
        """
        if len(data) < 4:
            return

        pos = 0

        # Minor version, major version
        if pos + 4 > len(data):
            return
        _minor = struct.unpack("<H", data[pos:pos + 2])[0]
        _major = struct.unpack("<H", data[pos + 2:pos + 4])[0]
        pos += 4

        # Integer constant pool
        int_count = self._read_u30(data, pos)
        pos = int_count[1]
        for _ in range(max(0, int_count[0] - 1)):
            _, pos = self._read_s32(data, pos)
            if pos >= len(data):
                return

        # Unsigned integer constant pool
        uint_count = self._read_u30(data, pos)
        pos = uint_count[1]
        for _ in range(max(0, uint_count[0] - 1)):
            _, pos = self._read_u30(data, pos)
            if pos >= len(data):
                return

        # Double constant pool
        double_count = self._read_u30(data, pos)
        pos = double_count[1]
        for _ in range(max(0, double_count[0] - 1)):
            pos += 8  # 8 bytes per double
            if pos > len(data):
                return

        # String constant pool — this is what we want!
        str_count = self._read_u30(data, pos)
        pos = str_count[1]
        strings = [""]  # Index 0 is always empty string

        for _ in range(max(0, str_count[0] - 1)):
            str_len, pos = self._read_u30(data, pos)
            if pos + str_len > len(data):
                break
            s = data[pos:pos + str_len].decode("utf-8", errors="replace")
            strings.append(s)
            pos += str_len

        # Classify strings as variables, methods, classes, etc.
        for s in strings:
            if not s or len(s) > 200:
                continue

            # Skip internal/framework strings
            if s.startswith("http://") or s.startswith("urn:"):
                continue

            # Class names (start with uppercase, contain package paths)
            if "." in s and not s.startswith("."):
                parts = s.split(".")
                if parts[-1] and parts[-1][0].isupper():
                    info.classes.append(s)
                elif parts[-1]:
                    info.namespaces.append(s)
                continue

            # Method/function names (common patterns)
            if s.startswith("get") or s.startswith("set"):
                if len(s) > 3 and s[3].isupper():
                    info.methods.append(s)
                    continue

            if s.startswith("on") and len(s) > 2 and s[2].isupper():
                info.methods.append(s)
                continue

            if s.startswith("handle") or s.startswith("init"):
                info.methods.append(s)
                continue

            # Game-related variable names
            game_keywords = {
                "health", "hp", "life", "lives", "score", "level",
                "ammo", "mana", "gold", "coins", "points", "damage",
                "speed", "power", "armor", "shield", "attack",
                "defense", "energy", "stamina", "exp", "experience",
                "player", "enemy", "boss", "weapon", "inventory",
                "stage", "wave", "combo", "multiplier", "timer",
                "position", "velocity", "rotation", "scale",
                "width", "height", "visible", "alpha", "name",
                "x", "y", "currentFrame", "totalFrames",
            }

            lower_s = s.lower()
            if lower_s in game_keywords or any(
                kw in lower_s for kw in game_keywords
            ):
                info.variables.append(s)
                continue

            # Action/event related
            event_keywords = {
                "click", "press", "release", "move", "enter",
                "exit", "load", "complete", "start", "stop",
                "pause", "resume", "reset", "update", "render",
                "collision", "hit", "die", "spawn", "shoot",
                "jump", "run", "walk", "idle", "attack",
            }
            if lower_s in event_keywords or any(
                kw in lower_s for kw in event_keywords
            ):
                info.methods.append(s)
                continue

            # Store remaining meaningful strings as constants
            if (len(s) >= 2 and s.isidentifier()
                    and not s.startswith("_")):
                info.constants.append(s)

    def _parse_do_action(
        self, data: bytes, info: ActionScriptInfo
    ) -> None:
        """
        Parse DoAction tag (ActionScript 1/2 bytecode).
        Extracts variable names and function names from AS2 bytecode.
        """
        pos = 0

        while pos < len(data):
            opcode = data[pos]
            pos += 1

            if opcode == 0x00:  # End
                break

            if opcode >= 0x80:
                # Action with data
                if pos + 2 > len(data):
                    break
                action_len = struct.unpack("<H", data[pos:pos + 2])[0]
                pos += 2
                action_data = data[pos:pos + action_len]
                pos += action_len

                if opcode == AS2_CONSTANT_POOL:
                    self._parse_as2_constants(action_data, info)

                elif opcode == AS2_PUSH:
                    self._parse_as2_push(action_data, info)

                elif opcode in (AS2_DEFINE_FUNCTION, AS2_DEFINE_FUNCTION2):
                    fname = self._read_string_at(action_data, 0)
                    if fname:
                        info.methods.append(fname)

    def _parse_as2_constants(
        self, data: bytes, info: ActionScriptInfo
    ) -> None:
        """Parse ActionScript 2 constant pool."""
        if len(data) < 2:
            return
        count = struct.unpack("<H", data[0:2])[0]
        pos = 2

        for _ in range(count):
            s = self._read_string_at(data, pos)
            if s is not None:
                pos += len(s) + 1
                if s and len(s) > 1 and s.isidentifier():
                    info.constants.append(s)
                    # Heuristic classification
                    lower_s = s.lower()
                    if any(kw in lower_s for kw in (
                        "health", "hp", "score", "level", "ammo",
                        "life", "gold", "mana", "power", "speed",
                    )):
                        info.variables.append(s)
            else:
                pos += 1

    def _parse_as2_push(
        self, data: bytes, info: ActionScriptInfo
    ) -> None:
        """Parse ActionScript 2 Push action to find string values."""
        pos = 0
        while pos < len(data):
            push_type = data[pos]
            pos += 1

            if push_type == 0:  # String
                s = self._read_string_at(data, pos)
                if s:
                    pos += len(s) + 1
                    if len(s) > 1 and s.isidentifier():
                        info.constants.append(s)
                else:
                    pos += 1
            elif push_type == 1:  # Float
                pos += 4
            elif push_type == 2:  # Null
                pass
            elif push_type == 3:  # Undefined
                pass
            elif push_type == 4:  # Register
                pos += 1
            elif push_type == 5:  # Boolean
                pos += 1
            elif push_type == 6:  # Double
                pos += 8
            elif push_type == 7:  # Integer
                pos += 4
            elif push_type == 8:  # Constant8
                pos += 1
            elif push_type == 9:  # Constant16
                pos += 2
            else:
                break

    # ── Utility Methods ──────────────────────────────────────────

    @staticmethod
    def _read_string_at(data: bytes, pos: int) -> Optional[str]:
        """Read a null-terminated string at position."""
        if pos >= len(data):
            return None
        end = data.find(b"\x00", pos)
        if end < 0:
            return None
        return data[pos:end].decode("utf-8", errors="replace")

    @staticmethod
    def _read_u30(data: bytes, pos: int) -> Tuple[int, int]:
        """Read AVM2 u30 variable-length integer. Returns (value, new_pos)."""
        result = 0
        shift = 0
        while pos < len(data):
            byte = data[pos]
            pos += 1
            result |= (byte & 0x7F) << shift
            if not (byte & 0x80):
                break
            shift += 7
            if shift > 28:
                break
        return (result, pos)

    @staticmethod
    def _read_s32(data: bytes, pos: int) -> Tuple[int, int]:
        """Read AVM2 s32 variable-length signed integer."""
        result = 0
        shift = 0
        while pos < len(data):
            byte = data[pos]
            pos += 1
            result |= (byte & 0x7F) << shift
            shift += 7
            if not (byte & 0x80):
                break
            if shift > 35:
                break
        # Sign extend
        if shift < 32 and (result & (1 << (shift - 1))):
            result -= (1 << shift)
        return (result, pos)

    def get_summary(self, analysis: SWFAnalysis) -> str:
        """Generate a human-readable summary of the analysis."""
        lines = [
            f"═══ SWF Analysis: {os.path.basename(analysis.filepath)} ═══",
            f"",
            f"Header:",
            f"  Version:     Flash {analysis.header.version}",
            f"  Compression: {analysis.header.compression}",
            f"  Dimensions:  {analysis.header.frame_width} x "
            f"{analysis.header.frame_height} px",
            f"  Frame rate:  {analysis.header.frame_rate:.1f} FPS",
            f"  Frames:      {analysis.header.frame_count}",
            f"  Language:     {'ActionScript 3' if analysis.is_as3 else 'ActionScript 2'}",
            f"  Tags:        {len(analysis.tags)}",
            f"  Assets:      {analysis.asset_count}",
            f"",
        ]

        as_info = analysis.actionscript

        if as_info.classes:
            lines.append(f"Classes ({len(as_info.classes)}):")
            for c in as_info.classes[:30]:
                lines.append(f"  • {c}")
            if len(as_info.classes) > 30:
                lines.append(f"  ... +{len(as_info.classes) - 30} more")
            lines.append("")

        if as_info.variables:
            lines.append(f"Game Variables ({len(as_info.variables)}):")
            for v in as_info.variables[:30]:
                lines.append(f"  ▸ {v}")
            if len(as_info.variables) > 30:
                lines.append(f"  ... +{len(as_info.variables) - 30} more")
            lines.append("")

        if as_info.methods:
            lines.append(f"Methods/Events ({len(as_info.methods)}):")
            for m in as_info.methods[:30]:
                lines.append(f"  ▹ {m}")
            if len(as_info.methods) > 30:
                lines.append(f"  ... +{len(as_info.methods) - 30} more")
            lines.append("")

        if as_info.frame_labels:
            lines.append(f"Frame Labels ({len(as_info.frame_labels)}):")
            for fl in as_info.frame_labels:
                lines.append(f"  ◆ {fl}")
            lines.append("")

        if as_info.constants:
            lines.append(f"Constants ({len(as_info.constants)}):")
            for c in as_info.constants[:20]:
                lines.append(f"  · {c}")
            if len(as_info.constants) > 20:
                lines.append(f"  ... +{len(as_info.constants) - 20} more")

        return "\n".join(lines)
