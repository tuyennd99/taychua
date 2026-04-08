"""
Memory Reader for Flash Player Game Assistant.
Uses Windows API ReadProcessMemory for read-only access.
Includes automatic value scanner (no external tools needed).

NOTE: Requires Administrator privileges to read process memory.
This module is for educational/single-player use only.
"""

import ctypes
import ctypes.wintypes
import struct
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple

from utils.logger import get_logger

logger = get_logger("MemoryReader")

# Windows API constants
PROCESS_VM_READ = 0x0010
PROCESS_QUERY_INFORMATION = 0x0400
MEM_COMMIT = 0x1000
PAGE_READWRITE = 0x04
PAGE_READONLY = 0x02
PAGE_EXECUTE_READ = 0x20
PAGE_EXECUTE_READWRITE = 0x40

# Readable page protections
READABLE_PROTECTIONS = {
    PAGE_READWRITE, PAGE_READONLY,
    PAGE_EXECUTE_READ, PAGE_EXECUTE_READWRITE,
}

# Windows API structures
kernel32 = ctypes.windll.kernel32


class MEMORY_BASIC_INFORMATION(ctypes.Structure):
    """Windows MEMORY_BASIC_INFORMATION structure."""
    _fields_ = [
        ("BaseAddress", ctypes.c_void_p),
        ("AllocationBase", ctypes.c_void_p),
        ("AllocationProtect", ctypes.wintypes.DWORD),
        ("RegionSize", ctypes.c_size_t),
        ("State", ctypes.wintypes.DWORD),
        ("Protect", ctypes.wintypes.DWORD),
        ("Type", ctypes.wintypes.DWORD),
    ]


class ValueType(Enum):
    """Supported value types for memory scanning."""
    INT32 = "int32"       # 4 bytes signed integer
    UINT32 = "uint32"     # 4 bytes unsigned integer
    INT16 = "int16"       # 2 bytes signed integer
    FLOAT = "float"       # 4 bytes float
    DOUBLE = "double"     # 8 bytes double
    BYTE = "byte"         # 1 byte


# Struct format and size for each value type
VALUE_FORMATS = {
    ValueType.INT32: ("<i", 4),
    ValueType.UINT32: ("<I", 4),
    ValueType.INT16: ("<h", 2),
    ValueType.FLOAT: ("<f", 4),
    ValueType.DOUBLE: ("<d", 8),
    ValueType.BYTE: ("<B", 1),
}


@dataclass
class ScanResult:
    """Result from a memory scan."""
    address: int
    value: float
    value_type: ValueType

    @property
    def hex_address(self) -> str:
        return f"0x{self.address:08X}"


class MemoryReader:
    """
    Read-only memory reader for Flash Player process.
    Includes automatic value scanner that finds memory addresses
    matching a target value (like Cheat Engine, but in Python).

    Usage:
        reader = MemoryReader(pid=1234)
        reader.open()

        # First scan: find all addresses with value 100
        reader.first_scan(100, ValueType.INT32)

        # Change value in game, then narrow down:
        reader.next_scan(95)  # value changed to 95

        # Read a known address
        value = reader.read_int(0x12345678)

        reader.close()
    """

    def __init__(self, pid: int, chunk_size: int = 4096):
        self.pid = pid
        self.chunk_size = chunk_size
        self._handle = None
        self._scan_results: Set[int] = set()
        self._scan_type: ValueType = ValueType.INT32
        # Stores addr -> value for changed/unchanged scans
        self._snapshot: Dict[int, float] = {}

    @property
    def is_open(self) -> bool:
        return self._handle is not None

    @property
    def scan_count(self) -> int:
        return len(self._scan_results)

    def open(self) -> bool:
        """
        Open the process for reading.
        Requires Administrator privileges.

        Returns:
            True if process opened successfully.
        """
        try:
            self._handle = kernel32.OpenProcess(
                PROCESS_VM_READ | PROCESS_QUERY_INFORMATION,
                False,
                self.pid,
            )
            if not self._handle:
                error = ctypes.get_last_error()
                logger.error(
                    "Failed to open process PID=%d (error=%d). "
                    "Run as Administrator?",
                    self.pid, error,
                )
                return False
            logger.info("Process opened [PID=%d]", self.pid)
            return True
        except Exception as e:
            logger.error("Failed to open process: %s", e)
            return False

    def close(self) -> None:
        """Close the process handle."""
        if self._handle:
            kernel32.CloseHandle(self._handle)
            self._handle = None
            self._scan_results.clear()
            logger.info("Process handle closed.")

    def get_base_address(self) -> Optional[int]:
        """
        Get the base address of flash.exe module.
        Specifically looks for the Flash Player executable module.

        Returns:
            Base address as integer, or None on failure.
        """
        if not self._handle:
            logger.error("Process not opened.")
            return None

        try:
            psapi = ctypes.windll.psapi
            MAX_MODULES = 1024
            hmodules = (ctypes.c_void_p * MAX_MODULES)()
            cb_needed = ctypes.wintypes.DWORD()

            success = psapi.EnumProcessModulesEx(
                self._handle,
                ctypes.byref(hmodules),
                ctypes.sizeof(hmodules),
                ctypes.byref(cb_needed),
                0x03,  # LIST_MODULES_ALL
            )
            if not success:
                logger.warning("EnumProcessModulesEx failed.")
                return None

            count = cb_needed.value // ctypes.sizeof(ctypes.c_void_p)
            name_buf = ctypes.create_unicode_buffer(260)

            for i in range(min(count, MAX_MODULES)):
                hmod = hmodules[i]
                if not hmod:
                    continue

                psapi.GetModuleBaseNameW(
                    self._handle, ctypes.c_void_p(hmod),
                    name_buf, 260,
                )
                mod_name = name_buf.value.lower()

                # Match flash.exe specifically
                if mod_name in ("flash.exe", "adobe_flash_player.exe",
                                "flashplayer.exe", "flashplayersa.exe"):
                    logger.info(
                        "Base address of %s: 0x%08X (PID=%d)",
                        name_buf.value, hmod, self.pid,
                    )
                    return hmod

            # Fallback: first module (= main exe)
            if hmodules[0]:
                addr = hmodules[0]
                psapi.GetModuleBaseNameW(
                    self._handle, ctypes.c_void_p(addr),
                    name_buf, 260,
                )
                logger.info(
                    "Base address (main module %s): 0x%08X",
                    name_buf.value, addr,
                )
                return addr

            logger.warning("Could not get base address.")
            return None
        except Exception as e:
            logger.error("get_base_address failed: %s", e)
            return None

    @property
    def base_address_hex(self) -> str:
        """Get base address of flash.exe formatted as hex string."""
        addr = self.get_base_address()
        if addr is not None:
            return f"0x{addr:08X}"
        return "N/A"

    def get_modules(self, flash_only: bool = True) -> List[Tuple[str, int, int]]:
        """
        Get loaded modules with their base addresses.

        Args:
            flash_only: If True, only return flash.exe and its
                        directly related modules. If False, return all.

        Returns:
            List of (module_name, base_address, module_size) tuples.
        """
        if not self._handle:
            return []

        try:
            psapi = ctypes.windll.psapi

            # MODULEINFO structure
            class MODULEINFO(ctypes.Structure):
                _fields_ = [
                    ("lpBaseOfDll", ctypes.c_void_p),
                    ("SizeOfImage", ctypes.wintypes.DWORD),
                    ("EntryPoint", ctypes.c_void_p),
                ]

            MAX_MODULES = 1024
            hmodules = (ctypes.c_void_p * MAX_MODULES)()
            cb_needed = ctypes.wintypes.DWORD()

            success = psapi.EnumProcessModulesEx(
                self._handle,
                ctypes.byref(hmodules),
                ctypes.sizeof(hmodules),
                ctypes.byref(cb_needed),
                0x03,
            )
            if not success:
                return []

            count = cb_needed.value // ctypes.sizeof(ctypes.c_void_p)
            modules = []
            name_buf = ctypes.create_unicode_buffer(260)
            path_buf = ctypes.create_unicode_buffer(512)

            # Get flash.exe directory for filtering
            flash_dir = None
            if flash_only and hmodules[0]:
                psapi.GetModuleFileNameExW(
                    self._handle, ctypes.c_void_p(hmodules[0]),
                    path_buf, 512,
                )
                flash_dir = os.path.dirname(path_buf.value).lower()

            for i in range(min(count, MAX_MODULES)):
                hmod = hmodules[i]
                if not hmod:
                    continue

                # Get module name
                psapi.GetModuleBaseNameW(
                    self._handle, ctypes.c_void_p(hmod),
                    name_buf, 260,
                )
                name = name_buf.value or f"<module_{i}>"

                # Get module size
                mod_info = MODULEINFO()
                psapi.GetModuleInformation(
                    self._handle, ctypes.c_void_p(hmod),
                    ctypes.byref(mod_info), ctypes.sizeof(mod_info),
                )
                size = mod_info.SizeOfImage

                if flash_only and flash_dir:
                    # Get full path and check if in flash.exe directory
                    psapi.GetModuleFileNameExW(
                        self._handle, ctypes.c_void_p(hmod),
                        path_buf, 512,
                    )
                    mod_dir = os.path.dirname(path_buf.value).lower()
                    mod_lower = name.lower()

                    # Include: flash.exe itself + modules in same directory
                    if (mod_dir == flash_dir or
                            "flash" in mod_lower or
                            mod_lower.endswith(".ocx")):
                        modules.append((name, hmod, size))
                else:
                    modules.append((name, hmod, size))

            logger.info("Found %d modules.", len(modules))
            return modules

        except Exception as e:
            logger.error("get_modules failed: %s", e)
            return []

    def read_bytes(self, address: int, size: int) -> Optional[bytes]:
        """
        Read raw bytes from process memory.

        Args:
            address: Memory address to read from.
            size: Number of bytes to read.

        Returns:
            Raw bytes or None on failure.
        """
        if not self._handle:
            logger.error("Process not opened.")
            return None

        buffer = ctypes.create_string_buffer(size)
        bytes_read = ctypes.c_size_t(0)

        success = kernel32.ReadProcessMemory(
            self._handle,
            ctypes.c_void_p(address),
            buffer,
            size,
            ctypes.byref(bytes_read),
        )

        if success and bytes_read.value == size:
            return buffer.raw
        return None

    def read_int(self, address: int, signed: bool = True) -> Optional[int]:
        """Read a 4-byte integer from memory."""
        data = self.read_bytes(address, 4)
        if data:
            fmt = "<i" if signed else "<I"
            return struct.unpack(fmt, data)[0]
        return None

    def read_int16(self, address: int, signed: bool = True) -> Optional[int]:
        """Read a 2-byte integer from memory."""
        data = self.read_bytes(address, 2)
        if data:
            fmt = "<h" if signed else "<H"
            return struct.unpack(fmt, data)[0]
        return None

    def read_float(self, address: int) -> Optional[float]:
        """Read a 4-byte float from memory."""
        data = self.read_bytes(address, 4)
        if data:
            return struct.unpack("<f", data)[0]
        return None

    def read_double(self, address: int) -> Optional[float]:
        """Read an 8-byte double from memory."""
        data = self.read_bytes(address, 8)
        if data:
            return struct.unpack("<d", data)[0]
        return None

    def read_byte(self, address: int) -> Optional[int]:
        """Read a single byte from memory."""
        data = self.read_bytes(address, 1)
        if data:
            return struct.unpack("<B", data)[0]
        return None

    def read_string(self, address: int, max_length: int = 256,
                    encoding: str = "utf-8") -> Optional[str]:
        """Read a null-terminated string from memory."""
        data = self.read_bytes(address, max_length)
        if data:
            null_pos = data.find(b'\x00')
            if null_pos >= 0:
                data = data[:null_pos]
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                return data.decode("latin-1")
        return None

    # ----------------------------------------------------------------
    # Automatic Value Scanner
    # ----------------------------------------------------------------

    def _get_memory_regions(self) -> List[Tuple[int, int]]:
        """
        Enumerate all readable memory regions of the target process.

        Returns:
            List of (base_address, region_size) tuples.
        """
        regions = []
        mbi = MEMORY_BASIC_INFORMATION()
        mbi_size = ctypes.sizeof(mbi)
        address = 0

        # Scan up to 2GB for 32-bit, 2TB for 64-bit (practical limit)
        max_address = 0x7FFFFFFF  # 32-bit user space

        while address < max_address:
            result = kernel32.VirtualQueryEx(
                self._handle,
                ctypes.c_void_p(address),
                ctypes.byref(mbi),
                mbi_size,
            )
            if result == 0:
                break

            # c_void_p returns None for address 0, coerce to int
            base = mbi.BaseAddress or 0
            region_size = mbi.RegionSize or 0

            # Only scan committed, readable regions
            if (mbi.State == MEM_COMMIT and
                    mbi.Protect in READABLE_PROTECTIONS and
                    region_size > 0):
                regions.append((base, region_size))

            # Move to next region
            next_addr = base + region_size
            if next_addr <= address:
                break
            address = next_addr

        logger.debug(
            "Found %d readable memory regions (total ~%.1f MB).",
            len(regions),
            sum(r[1] for r in regions) / (1024 * 1024),
        )
        return regions

    def first_scan(self, value, value_type: ValueType = ValueType.INT32,
                   progress_callback=None) -> int:
        """
        Scan all readable memory for addresses containing the target value.
        This is the initial scan - use next_scan() to narrow down results.

        Args:
            value: The value to search for.
            value_type: Type of value to scan for.
            progress_callback: Optional callback(scanned, total) for progress.

        Returns:
            Number of matching addresses found.
        """
        if not self._handle:
            logger.error("Process not opened for scanning.")
            return 0

        self._scan_results.clear()
        self._scan_type = value_type
        fmt, size = VALUE_FORMATS[value_type]

        # Pack the search value
        try:
            search_bytes = struct.pack(fmt, value)
        except struct.error as e:
            logger.error("Invalid value for type %s: %s", value_type, e)
            return 0

        regions = self._get_memory_regions()
        total_regions = len(regions)
        scanned = 0

        logger.info(
            "First scan: searching for %s = %s in %d regions...",
            value_type.value, value, total_regions,
        )

        for base, region_size in regions:
            # Read the entire region in chunks
            offset = 0
            while offset < region_size:
                chunk_len = min(self.chunk_size, region_size - offset)
                data = self.read_bytes(base + offset, chunk_len)

                if data:
                    # Search for the value in this chunk
                    pos = 0
                    while pos <= len(data) - size:
                        if data[pos:pos + size] == search_bytes:
                            addr = base + offset + pos
                            self._scan_results.add(addr)
                            self._snapshot[addr] = value
                        pos += 1  # Step by 1 for thorough scan

                offset += chunk_len

            scanned += 1
            if progress_callback and scanned % 50 == 0:
                progress_callback(scanned, total_regions)

        logger.info(
            "First scan complete: %d addresses found.", len(self._scan_results)
        )
        return len(self._scan_results)

    def next_scan(self, new_value, progress_callback=None) -> int:
        """
        Filter previous scan results by checking which addresses
        now contain the new value. Use after the value changes in-game.

        Args:
            new_value: The new value to filter by.
            progress_callback: Optional callback(checked, total) for progress.

        Returns:
            Number of remaining matching addresses.
        """
        if not self._scan_results:
            logger.warning("No previous scan results. Run first_scan() first.")
            return 0

        fmt, size = VALUE_FORMATS[self._scan_type]
        try:
            search_bytes = struct.pack(fmt, new_value)
        except struct.error as e:
            logger.error("Invalid value: %s", e)
            return 0

        remaining = set()
        total = len(self._scan_results)
        checked = 0

        logger.info(
            "Next scan: filtering %d addresses for value %s...",
            total, new_value,
        )

        for addr in self._scan_results:
            data = self.read_bytes(addr, size)
            if data and data == search_bytes:
                remaining.add(addr)

            checked += 1
            if progress_callback and checked % 1000 == 0:
                progress_callback(checked, total)

        self._scan_results = remaining
        logger.info(
            "Next scan complete: %d -> %d addresses.",
            total, len(remaining),
        )
        return len(remaining)

    def get_scan_results(self, max_results: int = 100) -> List[ScanResult]:
        """
        Get current scan results with their current values.

        Args:
            max_results: Maximum number of results to return.

        Returns:
            List of ScanResult objects.
        """
        results = []
        fmt, size = VALUE_FORMATS[self._scan_type]

        for addr in sorted(self._scan_results)[:max_results]:
            data = self.read_bytes(addr, size)
            if data:
                value = struct.unpack(fmt, data)[0]
                results.append(ScanResult(
                    address=addr,
                    value=value,
                    value_type=self._scan_type,
                ))
        return results

    def reset_scan(self) -> None:
        """Clear all scan results."""
        self._scan_results.clear()
        logger.info("Scan results cleared.")

    def scan_changed(self, progress_callback=None) -> int:
        """
        Keep only addresses whose value CHANGED since last scan.
        Workflow: scan → [perform action in game] → scan_changed
        → see what addresses were affected by the action.

        Returns:
            Number of remaining addresses.
        """
        if not self._scan_results:
            return 0

        fmt, size = VALUE_FORMATS[self._scan_type]
        changed = set()
        total = len(self._scan_results)
        checked = 0

        for addr in self._scan_results:
            data = self.read_bytes(addr, size)
            if data:
                current = struct.unpack(fmt, data)[0]
                old = self._snapshot.get(addr)
                if old is not None and current != old:
                    changed.add(addr)
                    # Update snapshot with new value
                    self._snapshot[addr] = current

            checked += 1
            if progress_callback and checked % 1000 == 0:
                progress_callback(checked, total)

        old_count = len(self._scan_results)
        self._scan_results = changed
        # Clean snapshot to only keep current results
        self._snapshot = {a: self._snapshot[a] for a in changed
                         if a in self._snapshot}
        logger.info(
            "Changed scan: %d → %d addresses.", old_count, len(changed)
        )
        return len(changed)

    def scan_unchanged(self, progress_callback=None) -> int:
        """
        Keep only addresses whose value has NOT changed since last scan.
        Useful for finding static/stable addresses.

        Returns:
            Number of remaining addresses.
        """
        if not self._scan_results:
            return 0

        fmt, size = VALUE_FORMATS[self._scan_type]
        unchanged = set()
        total = len(self._scan_results)
        checked = 0

        for addr in self._scan_results:
            data = self.read_bytes(addr, size)
            if data:
                current = struct.unpack(fmt, data)[0]
                old = self._snapshot.get(addr)
                if old is not None and current == old:
                    unchanged.add(addr)

            checked += 1
            if progress_callback and checked % 1000 == 0:
                progress_callback(checked, total)

        old_count = len(self._scan_results)
        self._scan_results = unchanged
        self._snapshot = {a: self._snapshot[a] for a in unchanged
                          if a in self._snapshot}
        logger.info(
            "Unchanged scan: %d → %d addresses.", old_count, len(unchanged)
        )
        return len(unchanged)

    # ----------------------------------------------------------------
    # Memory Snapshot Diff — find addresses changed by an action
    # ----------------------------------------------------------------

    def take_snapshot(self, value_type: ValueType = ValueType.INT32,
                     progress_callback=None) -> int:
        """
        Take a full memory snapshot. Store all readable values.
        Use BEFORE performing an action (clicking NPC, etc).

        Workflow:
            1. take_snapshot()     ← BEFORE clicking NPC
            2. [Click NPC in game]
            3. diff_snapshot()     ← AFTER clicking NPC
            4. Results = addresses that changed

        Args:
            value_type: Type of values to snapshot.
            progress_callback: Optional callback(scanned, total).

        Returns:
            Number of addresses captured.
        """
        if not self._handle:
            logger.error("Process not opened.")
            return 0

        self._scan_type = value_type
        self._snapshot.clear()
        self._scan_results.clear()
        fmt, size = VALUE_FORMATS[value_type]

        regions = self._get_memory_regions()
        total = len(regions)
        scanned = 0

        logger.info(
            "Taking memory snapshot (%s) across %d regions...",
            value_type.value, total,
        )

        for base, region_size in regions:
            offset = 0
            while offset < region_size:
                chunk_len = min(self.chunk_size, region_size - offset)
                data = self.read_bytes(base + offset, chunk_len)

                if data:
                    pos = 0
                    while pos <= len(data) - size:
                        addr = base + offset + pos
                        val = struct.unpack(fmt, data[pos:pos + size])[0]
                        self._snapshot[addr] = val
                        self._scan_results.add(addr)
                        pos += size  # Step by value size for speed

                offset += chunk_len

            scanned += 1
            if progress_callback and scanned % 50 == 0:
                progress_callback(scanned, total)

        logger.info(
            "Snapshot taken: %d addresses captured (%.1f MB of data).",
            len(self._snapshot),
            len(self._snapshot) * size / (1024 * 1024),
        )
        return len(self._snapshot)

    def diff_snapshot(self, progress_callback=None) -> int:
        """
        Compare current memory against the snapshot to find changed addresses.
        Use AFTER performing an action (clicking NPC, etc).

        Returns:
            Number of changed addresses found.
        """
        if not self._snapshot:
            logger.error("No snapshot taken. Call take_snapshot() first.")
            return 0

        fmt, size = VALUE_FORMATS[self._scan_type]
        changed = set()
        new_snapshot: Dict[int, float] = {}
        total = len(self._snapshot)
        checked = 0

        logger.info("Comparing %d addresses against snapshot...", total)

        for addr, old_val in list(self._snapshot.items()):
            data = self.read_bytes(addr, size)
            if data:
                current = struct.unpack(fmt, data)[0]
                if current != old_val:
                    changed.add(addr)
                    new_snapshot[addr] = current

            checked += 1
            if progress_callback and checked % 5000 == 0:
                progress_callback(checked, total)

        self._scan_results = changed
        self._snapshot = new_snapshot
        logger.info(
            "Diff complete: %d addresses changed out of %d.",
            len(changed), total,
        )
        return len(changed)
