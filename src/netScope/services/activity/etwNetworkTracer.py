"""Windows ETW real-time TCP/UDP network tracer using advapi32.dll via ctypes.

Requires Administrator rights. Uses a dedicated system logger session name so it
never collides with the shared "NT Kernel Logger" session.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable
from ctypes import wintypes

from netScope import appConfig
from netScope.services.activity.etwEventParser import NetworkEvent, parseNetworkEvent

logger = logging.getLogger(__name__)

EVENT_TRACE_REAL_TIME_MODE = 0x00000100
EVENT_TRACE_SYSTEM_LOGGER_MODE = 0x02000000
EVENT_TRACE_FLAG_NETWORK_TCPIP = 0x00010000
WNODE_FLAG_TRACED_GUID = 0x00020000
PROCESS_TRACE_MODE_REAL_TIME = 0x00000100
PROCESS_TRACE_MODE_EVENT_RECORD = 0x10000000
EVENT_TRACE_CONTROL_STOP = 1

ERROR_SUCCESS = 0
ERROR_ALREADY_EXISTS = 183
ERROR_WMI_INSTANCE_NOT_FOUND = 4201
INVALID_PROCESSTRACE_HANDLE = ctypes.c_uint64(-1).value


class Guid(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def toString(self) -> str:
        d4 = bytes(self.Data4)
        return f"{self.Data1:08x}-{self.Data2:04x}-{self.Data3:04x}-{d4[:2].hex()}-{d4[2:].hex()}"


class WnodeHeader(ctypes.Structure):
    _fields_ = [
        ("BufferSize", ctypes.c_ulong),
        ("ProviderId", ctypes.c_ulong),
        ("HistoricalContext", ctypes.c_uint64),
        ("TimeStamp", ctypes.c_int64),
        ("Guid", Guid),
        ("ClientContext", ctypes.c_ulong),
        ("Flags", ctypes.c_ulong),
    ]


class EventTraceProperties(ctypes.Structure):
    _fields_ = [
        ("Wnode", WnodeHeader),
        ("BufferSize", ctypes.c_ulong),
        ("MinimumBuffers", ctypes.c_ulong),
        ("MaximumBuffers", ctypes.c_ulong),
        ("MaximumFileSize", ctypes.c_ulong),
        ("LogFileMode", ctypes.c_ulong),
        ("FlushTimer", ctypes.c_ulong),
        ("EnableFlags", ctypes.c_ulong),
        ("AgeLimit", ctypes.c_long),
        ("NumberOfBuffers", ctypes.c_ulong),
        ("FreeBuffers", ctypes.c_ulong),
        ("EventsLost", ctypes.c_ulong),
        ("BuffersWritten", ctypes.c_ulong),
        ("LogBuffersLost", ctypes.c_ulong),
        ("RealTimeBuffersLost", ctypes.c_ulong),
        ("LoggerThreadId", ctypes.c_void_p),
        ("LogFileNameOffset", ctypes.c_ulong),
        ("LoggerNameOffset", ctypes.c_ulong),
    ]


class EventDescriptor(ctypes.Structure):
    _fields_ = [
        ("Id", ctypes.c_ushort),
        ("Version", ctypes.c_ubyte),
        ("Channel", ctypes.c_ubyte),
        ("Level", ctypes.c_ubyte),
        ("Opcode", ctypes.c_ubyte),
        ("Task", ctypes.c_ushort),
        ("Keyword", ctypes.c_uint64),
    ]


class EventHeader(ctypes.Structure):
    _fields_ = [
        ("Size", ctypes.c_ushort),
        ("HeaderType", ctypes.c_ushort),
        ("Flags", ctypes.c_ushort),
        ("EventProperty", ctypes.c_ushort),
        ("ThreadId", ctypes.c_ulong),
        ("ProcessId", ctypes.c_ulong),
        ("TimeStamp", ctypes.c_int64),
        ("ProviderId", Guid),
        ("EventDescriptor", EventDescriptor),
        ("KernelTime", ctypes.c_ulong),
        ("UserTime", ctypes.c_ulong),
        ("ActivityId", Guid),
    ]


class EtwBufferContext(ctypes.Structure):
    _fields_ = [
        ("ProcessorNumber", ctypes.c_ubyte),
        ("Alignment", ctypes.c_ubyte),
        ("LoggerId", ctypes.c_ushort),
    ]


class EventRecord(ctypes.Structure):
    _fields_ = [
        ("EventHeader", EventHeader),
        ("BufferContext", EtwBufferContext),
        ("ExtendedDataCount", ctypes.c_ushort),
        ("UserDataLength", ctypes.c_ushort),
        ("ExtendedData", ctypes.c_void_p),
        ("UserData", ctypes.c_void_p),
        ("UserContext", ctypes.c_void_p),
    ]


class EventTraceHeader(ctypes.Structure):
    _fields_ = [
        ("Size", ctypes.c_ushort),
        ("FieldTypeFlags", ctypes.c_ushort),
        ("TypeLevelVersion", ctypes.c_ulong),
        ("ThreadId", ctypes.c_ulong),
        ("ProcessId", ctypes.c_ulong),
        ("TimeStamp", ctypes.c_int64),
        ("Guid", Guid),
        ("KernelTime", ctypes.c_ulong),
        ("UserTime", ctypes.c_ulong),
    ]


class EventTrace(ctypes.Structure):
    _fields_ = [
        ("Header", EventTraceHeader),
        ("InstanceId", ctypes.c_ulong),
        ("ParentInstanceId", ctypes.c_ulong),
        ("ParentGuid", Guid),
        ("MofData", ctypes.c_void_p),
        ("MofLength", ctypes.c_ulong),
        ("BufferContext", EtwBufferContext),
    ]


class TimeZoneInformation(ctypes.Structure):
    _fields_ = [
        ("Bias", ctypes.c_long),
        ("StandardName", ctypes.c_wchar * 32),
        ("StandardDate", ctypes.c_ushort * 8),
        ("StandardBias", ctypes.c_long),
        ("DaylightName", ctypes.c_wchar * 32),
        ("DaylightDate", ctypes.c_ushort * 8),
        ("DaylightBias", ctypes.c_long),
    ]


class TraceLogfileHeader(ctypes.Structure):
    _fields_ = [
        ("BufferSize", ctypes.c_ulong),
        ("Version", ctypes.c_ulong),
        ("ProviderVersion", ctypes.c_ulong),
        ("NumberOfProcessors", ctypes.c_ulong),
        ("EndTime", ctypes.c_int64),
        ("TimerResolution", ctypes.c_ulong),
        ("MaximumFileSize", ctypes.c_ulong),
        ("LogFileMode", ctypes.c_ulong),
        ("BuffersWritten", ctypes.c_ulong),
        ("LogInstanceGuid", Guid),
        ("LoggerName", ctypes.c_wchar_p),
        ("LogFileName", ctypes.c_wchar_p),
        ("TimeZone", TimeZoneInformation),
        ("BootTime", ctypes.c_int64),
        ("PerfFreq", ctypes.c_int64),
        ("StartTime", ctypes.c_int64),
        ("ReservedFlags", ctypes.c_ulong),
        ("BuffersLost", ctypes.c_ulong),
    ]


EventRecordCallbackType = ctypes.WINFUNCTYPE(None, ctypes.POINTER(EventRecord))


class EventTraceLogfileW(ctypes.Structure):
    _fields_ = [
        ("LogFileName", ctypes.c_wchar_p),
        ("LoggerName", ctypes.c_wchar_p),
        ("CurrentTime", ctypes.c_int64),
        ("BuffersRead", ctypes.c_ulong),
        ("ProcessTraceMode", ctypes.c_ulong),
        ("CurrentEvent", EventTrace),
        ("LogfileHeader", TraceLogfileHeader),
        ("BufferCallback", ctypes.c_void_p),
        ("BufferSize", ctypes.c_ulong),
        ("Filled", ctypes.c_ulong),
        ("EventsLost", ctypes.c_ulong),
        ("EventRecordCallback", EventRecordCallbackType),
        ("IsKernelTrace", ctypes.c_ulong),
        ("Context", ctypes.c_void_p),
    ]


def _loadAdvapi32() -> ctypes.WinDLL:
    dll = ctypes.WinDLL("advapi32", use_last_error=True)
    dll.StartTraceW.argtypes = [
        ctypes.POINTER(ctypes.c_uint64),
        wintypes.LPCWSTR,
        ctypes.c_void_p,
    ]
    dll.StartTraceW.restype = ctypes.c_ulong

    dll.ControlTraceW.argtypes = [
        ctypes.c_uint64,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.c_ulong,
    ]
    dll.ControlTraceW.restype = ctypes.c_ulong

    dll.OpenTraceW.argtypes = [ctypes.POINTER(EventTraceLogfileW)]
    dll.OpenTraceW.restype = ctypes.c_uint64

    dll.ProcessTrace.argtypes = [
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.c_ulong,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    dll.ProcessTrace.restype = ctypes.c_ulong

    dll.CloseTrace.argtypes = [ctypes.c_uint64]
    dll.CloseTrace.restype = ctypes.c_ulong
    return dll


def _buildPropertiesBuffer(sessionName: str) -> ctypes.Array[ctypes.c_char]:
    """Allocate EVENT_TRACE_PROPERTIES followed by space for the session name."""
    nameBytes = (sessionName + "\0").encode("utf-16-le")
    headerSize = ctypes.sizeof(EventTraceProperties)
    totalSize = headerSize + max(len(nameBytes) + 64, 512)
    rawBuffer = ctypes.create_string_buffer(totalSize)
    props = EventTraceProperties.from_buffer(rawBuffer)
    props.Wnode.BufferSize = totalSize
    props.Wnode.ClientContext = 1  # QPC clock
    props.Wnode.Flags = WNODE_FLAG_TRACED_GUID
    props.BufferSize = 64
    props.MinimumBuffers = 4
    props.MaximumBuffers = 64
    props.LogFileMode = EVENT_TRACE_REAL_TIME_MODE | EVENT_TRACE_SYSTEM_LOGGER_MODE
    props.FlushTimer = 1
    props.EnableFlags = EVENT_TRACE_FLAG_NETWORK_TCPIP
    props.LoggerNameOffset = headerSize
    return rawBuffer


class EtwNetworkTracer:
    """Starts a real-time Windows ETW session and delivers parsed NetworkEvents."""

    def __init__(
        self,
        onEvent: Callable[[NetworkEvent], None],
        sessionName: str = appConfig.etwSessionName,
    ) -> None:
        self._onEvent = onEvent
        self._sessionName = sessionName
        self._advapi32 = _loadAdvapi32()
        self._sessionHandle = ctypes.c_uint64(0)
        self._traceHandle = INVALID_PROCESSTRACE_HANDLE
        self._callbackRef: EventRecordCallbackType | None = None
        self._processThread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._stopped = False

    def start(self) -> None:
        """Stop any stale session, start a fresh ETW session, and begin reading events."""
        self._stopStaleSession()
        propsBuffer = _buildPropertiesBuffer(self._sessionName)
        sessionHandle = ctypes.c_uint64(0)
        status = self._advapi32.StartTraceW(
            ctypes.byref(sessionHandle), self._sessionName, propsBuffer
        )
        if status != ERROR_SUCCESS:
            raise OSError(status, f"StartTraceW failed with Windows error {status}")
        self._sessionHandle = sessionHandle

        self._callbackRef = EventRecordCallbackType(self._handleRecord)
        logfile = EventTraceLogfileW()
        logfile.LoggerName = self._sessionName
        logfile.ProcessTraceMode = PROCESS_TRACE_MODE_REAL_TIME | PROCESS_TRACE_MODE_EVENT_RECORD
        logfile.EventRecordCallback = self._callbackRef

        traceHandle = self._advapi32.OpenTraceW(ctypes.byref(logfile))
        if traceHandle == INVALID_PROCESSTRACE_HANDLE:
            errorCode = ctypes.get_last_error()
            self._stopSession()
            raise OSError(errorCode, f"OpenTraceW failed with Windows error {errorCode}")
        self._traceHandle = traceHandle

        self._processThread = threading.Thread(
            target=self._runProcessTrace, name="netScopeEtwTrace", daemon=True
        )
        self._processThread.start()

    def stop(self) -> None:
        """Stop the ETW session and close the consumer handle."""
        with self._lock:
            if self._stopped:
                return
            self._stopped = True
        self._stopSession()
        if self._traceHandle != INVALID_PROCESSTRACE_HANDLE:
            self._advapi32.CloseTrace(self._traceHandle)
            self._traceHandle = INVALID_PROCESSTRACE_HANDLE
        if self._processThread is not None and self._processThread.is_alive():
            self._processThread.join(timeout=3.0)

    def _runProcessTrace(self) -> None:
        handleArray = (ctypes.c_uint64 * 1)(self._traceHandle)
        status = self._advapi32.ProcessTrace(handleArray, 1, None, None)
        if status != ERROR_SUCCESS and not self._stopped:
            logger.warning("ProcessTrace ended with status %s", status)

    def _handleRecord(self, recordPtr: ctypes.POINTER(EventRecord)) -> None:
        try:
            record = recordPtr.contents
            length = record.UserDataLength
            if not record.UserData or length <= 0:
                return
            providerGuid = record.EventHeader.ProviderId.toString()
            opcode = record.EventHeader.EventDescriptor.Opcode
            payload = ctypes.string_at(record.UserData, length)
            event = parseNetworkEvent(providerGuid, opcode, payload)
            if event is not None:
                self._onEvent(event)
        except Exception:  # noqa: BLE001 - never let Python exceptions cross into C
            logger.debug("Ignoring malformed ETW record", exc_info=True)

    def _stopStaleSession(self) -> None:
        propsBuffer = _buildPropertiesBuffer(self._sessionName)
        status = self._advapi32.ControlTraceW(
            0, self._sessionName, propsBuffer, EVENT_TRACE_CONTROL_STOP
        )
        if status not in (ERROR_SUCCESS, ERROR_WMI_INSTANCE_NOT_FOUND):
            logger.debug("Cleanup of prior ETW session returned %s", status)

    def _stopSession(self) -> None:
        propsBuffer = _buildPropertiesBuffer(self._sessionName)
        self._advapi32.ControlTraceW(
            self._sessionHandle.value, self._sessionName, propsBuffer, EVENT_TRACE_CONTROL_STOP
        )
        self._sessionHandle = ctypes.c_uint64(0)
