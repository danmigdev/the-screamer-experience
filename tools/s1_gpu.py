"""Match the renderer's Windows adapter to Vulkan, NCNN and the NVIDIA monitor."""
import ctypes as c
from dataclasses import dataclass
import re
import subprocess
from uuid import UUID


@dataclass(frozen=True)
class Adapter:
    name: str
    luid: str
    vendor: int
    uuid: str


def vulkan_adapters():
    """Query Vulkan 1.1 directly. Setup does not require the Vulkan SDK or vulkaninfo."""
    u32, ptr = c.c_uint32, c.c_void_p

    class Application(c.Structure):
        _fields_ = [('type', u32), ('next', ptr), ('name', ptr), ('version', u32),
                    ('engine', ptr), ('engineVersion', u32), ('api', u32)]

    class CreateInfo(c.Structure):
        _fields_ = [('type', u32), ('next', ptr), ('flags', u32), ('app', c.POINTER(Application)),
                    ('layerCount', u32), ('layers', ptr), ('extensionCount', u32), ('extensions', ptr)]

    class DeviceID(c.Structure):
        _fields_ = [('type', u32), ('next', ptr), ('uuid', c.c_ubyte * 16), ('driver', c.c_ubyte * 16),
                    ('luid', c.c_ubyte * 8), ('nodes', u32), ('valid', u32)]

    class Properties(c.Structure):
        # VkPhysicalDeviceProperties2 through deviceName, with space for the remaining
        # pipeline cache UUID, device limits and sparse properties (unused here).
        _fields_ = [('type', u32), ('next', c.POINTER(DeviceID)), ('api', u32), ('driver', u32),
                    ('vendor', u32), ('device', u32), ('kind', u32), ('name', c.c_char * 256),
                    ('unused', c.c_uint64 * 256)]

    vk = c.WinDLL('vulkan-1.dll', winmode=0x800)  # System32 only
    vk.vkCreateInstance.argtypes = [c.POINTER(CreateInfo), ptr, c.POINTER(ptr)]
    vk.vkDestroyInstance.argtypes = [ptr, ptr]
    vk.vkDestroyInstance.restype = None
    vk.vkEnumeratePhysicalDevices.argtypes = [ptr, c.POINTER(u32), c.POINTER(ptr)]
    vk.vkGetPhysicalDeviceProperties2.argtypes = [ptr, c.POINTER(Properties)]
    vk.vkGetPhysicalDeviceProperties2.restype = None
    app = Application(api=(1 << 22) | (1 << 12))
    info = CreateInfo(type=1, app=c.pointer(app))
    instance = ptr()
    if vk.vkCreateInstance(c.byref(info), None, c.byref(instance)):
        raise RuntimeError('Vulkan 1.1 is unavailable')
    try:
        count = u32()
        if vk.vkEnumeratePhysicalDevices(instance, c.byref(count), None) or not 1 <= count.value <= 256:
            raise RuntimeError('Cannot enumerate Vulkan devices')
        devices = (ptr * count.value)()
        if vk.vkEnumeratePhysicalDevices(instance, c.byref(count), devices) or count.value != len(devices):
            raise RuntimeError('Vulkan inventory changed during enumeration')
        result = []
        for device in devices:
            identity = DeviceID(type=1000071004)  # VK_STRUCTURE_TYPE_PHYSICAL_DEVICE_ID_PROPERTIES
            properties = Properties(type=1000059001, next=c.pointer(identity))
            vk.vkGetPhysicalDeviceProperties2(device, c.byref(properties))
            luid = bytes(identity.luid).hex() if identity.valid else ''
            result.append(Adapter(properties.name.decode('utf-8'), luid, properties.vendor,
                                  'GPU-' + str(UUID(bytes=bytes(identity.uuid)))))
        return result
    finally:
        vk.vkDestroyInstance(instance, None)


def select(adapters, luid):
    # Standalone developer runs lack a rendering parent. Only a single eligible GPU is unambiguous.
    if luid is not None and not re.fullmatch('[0-9a-f]{16}', luid):
        raise ValueError('Invalid renderer adapter ID')
    matches = [a for a in adapters if (a.vendor == 0x10de if luid is None else a.luid == luid)]
    if len(matches) != 1 or not matches[0].luid:
        raise ValueError('Cannot identify a unique renderer GPU in Vulkan')
    chosen = matches[0]
    if chosen.vendor != 0x10de:
        raise ValueError('The selected adapter cannot be monitored by this NVIDIA profile')
    if not chosen.name or sum(a.name == chosen.name for a in adapters) != 1:
        raise ValueError('The upscaler cannot distinguish adapters with identical names')
    return chosen


def backend_index(log, name):
    # The pinned NCNN executable lists its own ordinals. They need not equal DXGI or NVIDIA indices.
    rows = re.findall(r'^\[(\d+) (.+?)\][ \t]+queueC=', log, re.MULTILINE)
    indices = [int(i) for i, label in rows if label == name]
    if len(indices) != 1 or sorted(int(i) for i, _ in rows) != list(range(len(rows))):
        raise ValueError('GPU selection failed: cannot match the renderer in the upscaler device list')
    return indices[0]


def inspect_backend(root, name):
    # Upscayl 2.15 has no list switch. An out-of-range index lists devices and exits before
    # reading an image or starting inference. Require that exact refusal from the verified binary.
    result = subprocess.run([root/'bin/upscayl-bin.exe', '-i', 'probe-input.png', '-o', 'probe-output.png',
                             '-g', '999999'], cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            timeout=20, encoding='utf-8', errors='replace')
    if result.returncode not in (-1, 0xffffffff) or 'Error: Invalid GPU Device' not in result.stdout:
        raise ValueError('Upscaler did not return its device list')
    return backend_index(result.stdout, name)
