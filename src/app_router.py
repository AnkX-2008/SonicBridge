import logging
import ctypes
from ctypes import wintypes

# Suppress comtypes code-generation info/warning spam in the terminal
logging.getLogger("comtypes").setLevel(logging.ERROR)

import psutil
import comtypes
from comtypes import GUID, HRESULT, IUnknown, COMMETHOD, COMError, CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

combase = ctypes.WinDLL("combase.dll")

WindowsCreateString = combase.WindowsCreateString
WindowsCreateString.argtypes = [wintypes.LPCWSTR, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
WindowsCreateString.restype = HRESULT

WindowsDeleteString = combase.WindowsDeleteString
WindowsDeleteString.argtypes = [ctypes.c_void_p]
WindowsDeleteString.restype = HRESULT

RoGetActivationFactory = combase.RoGetActivationFactory
RoGetActivationFactory.argtypes = [ctypes.c_void_p, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
RoGetActivationFactory.restype = HRESULT

DEVINTERFACE_AUDIO_RENDER = "{e6327cad-dcec-4949-ae8a-991e976a79d2}"

IID_POLICY_CONFIG_21H2 = GUID("{ab3d4648-e242-459f-b02f-541c70306324}")
IID_POLICY_CONFIG_LEGACY = GUID("{2a59116d-6c4f-45e0-a74f-707e3fef9258}")

IGNORED_PROCESSES = {"svchost.exe", "audiodg.exe", "system", "idle"}


class IInspectable(IUnknown):
    _iid_ = GUID("{AF86E2E0-B12D-4c6a-9C5A-D7AA65101E90}")
    _methods_ = [
        COMMETHOD([], HRESULT, "GetIids"),
        COMMETHOD([], HRESULT, "GetRuntimeClassName"),
        COMMETHOD([], HRESULT, "GetTrustLevel"),
    ]


def _build_policy_interface(iid: GUID, reserved_slots: int):
    class _AudioPolicyConfigFactory(IInspectable):
        _iid_ = iid
        _methods_ = [
            *[COMMETHOD([], HRESULT, f"_reserved_{i}") for i in range(reserved_slots)],
            COMMETHOD(
                [],
                HRESULT,
                "SetPersistedDefaultAudioEndpoint",
                (["in"], wintypes.UINT, "processId"),
                (["in"], ctypes.c_int, "flow"),
                (["in"], ctypes.c_int, "role"),
                (["in"], ctypes.c_void_p, "deviceId"),
            ),
            COMMETHOD(
                [],
                HRESULT,
                "GetPersistedDefaultAudioEndpoint",
                (["in"], wintypes.UINT, "processId"),
                (["in"], ctypes.c_int, "flow"),
                (["in"], ctypes.c_int, "role"),
                (["out"], ctypes.POINTER(ctypes.c_void_p), "deviceId"),
            ),
            COMMETHOD([], HRESULT, "ClearAllPersistedApplicationDefaultEndpoints"),
        ]

    return _AudioPolicyConfigFactory


IAudioPolicyConfigFactory21H2 = _build_policy_interface(IID_POLICY_CONFIG_21H2, 19)
IAudioPolicyConfigFactoryLegacy = _build_policy_interface(IID_POLICY_CONFIG_LEGACY, 15)


def _make_hstring(text: str) -> ctypes.c_void_p:
    hstr = ctypes.c_void_p()
    hr = WindowsCreateString(text, len(text), ctypes.byref(hstr))
    if hr != 0:
        raise OSError(f"WindowsCreateString failed: HRESULT {hr:#x}")
    return hstr


def _get_policy_factory():
    class_id = _make_hstring("Windows.Media.Internal.AudioPolicyConfig")
    try:
        candidates = [
            (IID_POLICY_CONFIG_21H2, IAudioPolicyConfigFactory21H2),
            (IID_POLICY_CONFIG_LEGACY, IAudioPolicyConfigFactoryLegacy),
        ]
        for iid, iface in candidates:
            raw_ptr = ctypes.c_void_p()
            hr = RoGetActivationFactory(class_id, ctypes.byref(iid), ctypes.byref(raw_ptr))
            if hr == 0 and raw_ptr.value:
                return ctypes.cast(raw_ptr, ctypes.POINTER(iface))
        raise RuntimeError("Could not acquire IAudioPolicyConfigFactory on this Windows build.")
    finally:
        WindowsDeleteString(class_id)


def _get_endpoint_volume_interface(endpoint_id: str):
    """Activates IAudioEndpointVolume for a given MMDevice endpoint ID."""
    comtypes.CoInitialize()
    enumerator = AudioUtilities.GetDeviceEnumerator()
    mm_device = enumerator.GetDevice(endpoint_id)
    interface = mm_device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return ctypes.cast(interface, ctypes.POINTER(IAudioEndpointVolume))


def get_endpoint_volume_state(endpoint_id: str) -> tuple[float, bool]:
    """Returns (volume_scalar [0.0..1.0], is_muted) for a playback endpoint."""
    try:
        vol = _get_endpoint_volume_interface(endpoint_id)
        scalar = float(vol.GetMasterVolumeLevelScalar())
        muted = bool(vol.GetMute())
        return scalar, muted
    except Exception:
        return 1.0, False


def set_endpoint_volume(endpoint_id: str, scalar: float) -> bool:
    """Sets master volume [0.0..1.0] on a specific playback endpoint."""
    try:
        vol = _get_endpoint_volume_interface(endpoint_id)
        clamped = max(0.0, min(1.0, float(scalar)))
        vol.SetMasterVolumeLevelScalar(clamped, None)
        return True
    except Exception:
        return False


def set_endpoint_mute(endpoint_id: str, muted: bool) -> bool:
    """Sets mute state on a specific playback endpoint."""
    try:
        vol = _get_endpoint_volume_interface(endpoint_id)
        vol.SetMute(1 if muted else 0, None)
        return True
    except Exception:
        return False


def get_render_endpoints():
    """Returns active Windows playback endpoints with their MMDevice endpoint IDs."""
    comtypes.CoInitialize()
    endpoints = []
    for dev in AudioUtilities.GetAllDevices():
        try:
            if dev.id and dev.id.startswith("{0.0.0.") and getattr(dev.state, "value", dev.state) == 1:
                name = dev.FriendlyName or dev.id
                if "Hands-Free" not in name and "AG Audio" not in name:
                    endpoints.append({"id": dev.id, "name": name})
        except Exception:
            continue
    return endpoints


def get_active_audio_apps():
    """Returns active user audio-producing applications grouped by executable name."""
    comtypes.CoInitialize()
    apps = {}
    for session in AudioUtilities.GetAllSessions():
        if session.Process:
            try:
                exe_name = session.Process.name()
                if exe_name.lower() in IGNORED_PROCESSES:
                    continue
                if exe_name not in apps:
                    apps[exe_name] = {
                        "name": exe_name,
                        "pid": session.Process.pid,
                    }
            except Exception:
                continue
    return sorted(apps.values(), key=lambda x: x["name"].lower())


def route_app_to_endpoint(exe_name: str, endpoint_id: str | None):
    """
    Assigns all processes matching `exe_name` to `endpoint_id`.
    Pass `endpoint_id=None` to reset the app back to Windows Default.
    """
    comtypes.CoInitialize()
    factory = _get_policy_factory()

    prioritized_pids = []
    for session in AudioUtilities.GetAllSessions():
        if session.Process:
            try:
                if session.Process.name().lower() == exe_name.lower():
                    prioritized_pids.append(session.Process.pid)
            except Exception:
                continue

    for p in psutil.process_iter(["pid", "name"]):
        try:
            if p.info["name"] and p.info["name"].lower() == exe_name.lower():
                if p.info["pid"] not in prioritized_pids:
                    prioritized_pids.append(p.info["pid"])
        except Exception:
            continue

    if not prioritized_pids:
        return False

    h_device = None
    if endpoint_id:
        mmdev_path = f"\\\\?\\SWD#MMDEVAPI#{endpoint_id}#{DEVINTERFACE_AUDIO_RENDER}"
        h_device = _make_hstring(mmdev_path)

    routed_any = False
    try:
        for pid in prioritized_pids:
            for role in (0, 2):
                try:
                    factory.SetPersistedDefaultAudioEndpoint(pid, 0, role, h_device)
                    routed_any = True
                except (COMError, OSError, Exception):
                    continue
        return routed_any
    finally:
        if h_device:
            WindowsDeleteString(h_device)


def reset_all_app_routes():
    """Clears all persisted per-app audio endpoint overrides."""
    comtypes.CoInitialize()
    factory = _get_policy_factory()
    try:
        factory.ClearAllPersistedApplicationDefaultEndpoints()
    except (COMError, OSError, Exception):
        pass