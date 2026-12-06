import Foundation
import IOKit

struct USBGoggles: Equatable {
    let registryID: UInt64
    let inUseByAssistant: Bool

    static func connected() -> [Self] {
        var iterator: io_iterator_t = 0
        let matching = IOServiceMatching("IOUSBHostDevice")
        guard IOServiceGetMatchingServices(kIOMainPortDefault, matching, &iterator) == KERN_SUCCESS else {
            return []
        }
        defer { IOObjectRelease(iterator) }

        var devices: [Self] = []
        while case let service = IOIteratorNext(iterator), service != IO_OBJECT_NULL {
            defer { IOObjectRelease(service) }
            guard (property("idVendor", of: service) as? NSNumber)?.intValue == 0x2ca3,
                  (property("idProduct", of: service) as? NSNumber)?.intValue == 0x0020 else {
                continue
            }
            var id: UInt64 = 0
            guard IORegistryEntryGetRegistryEntryID(service, &id) == KERN_SUCCESS else { continue }
            let owner = property("UsbExclusiveOwner", of: service) as? String
            devices.append(Self(registryID: id, inUseByAssistant: owner?.contains("DJIService") == true))
        }
        return devices
    }

    private static func property(_ key: String, of service: io_service_t) -> AnyObject? {
        IORegistryEntryCreateCFProperty(service, key as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue()
    }
}
