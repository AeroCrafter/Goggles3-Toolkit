// Read-only USB probe for DJI Goggles 3.
// Enumerates every interface and endpoint exposed by the goggles, then
// performs one short bulk-IN read on the vendor-specific interfaces to see
// whether any raw stream (e.g. I/Q) flows without a command handshake.
// No writes, no firmware commands, no interface claims on mass storage/RNDIS.

#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { kDJIVendorID = 0x2CA3, kGoggles3ProductID = 0x0020 };

static uint32_t unsignedProperty(io_registry_entry_t service, CFStringRef key) {
    CFTypeRef value = IORegistryEntryCreateCFProperty(service, key, kCFAllocatorDefault, 0);
    uint32_t result = UINT32_MAX;
    if (value != NULL && CFGetTypeID(value) == CFNumberGetTypeID()) {
        CFNumberGetValue((CFNumberRef)value, kCFNumberSInt32Type, &result);
    }
    if (value != NULL) CFRelease(value);
    return result;
}

static const char *endpointType(uint8_t type) {
    switch (type) {
        case kUSBControl: return "control";
        case kUSBIsoc: return "isoc";
        case kUSBBulk: return "bulk";
        case kUSBInterrupt: return "interrupt";
        default: return "?";
    }
}

static void hexDump(const uint8_t *data, UInt32 length) {
    UInt32 shown = length > 48 ? 48 : length;
    for (UInt32 i = 0; i < shown; ++i) {
        printf("%02x", data[i]);
        if (i + 1 < shown) printf(" ");
    }
    if (length > shown) printf(" ... (%u bytes total)", length);
    printf("\n");
}

struct InterfaceSummary {
    io_registry_entry_t service;
    uint32_t number, cls, subclass, protocol, endpoints;
    bool claimed;
};

static void probeVendorInterface(const struct InterfaceSummary *iface) {
    IOCFPlugInInterface **plugin = NULL;
    SInt32 score = 0;
    IOReturn status = IOCreatePlugInInterfaceForService(
        iface->service, kIOUSBInterfaceUserClientTypeID, kIOCFPlugInInterfaceID, &plugin, &score);
    if (status != kIOReturnSuccess || plugin == NULL) {
        printf("  open failed: IOCreatePlugIn 0x%08x\n", (unsigned)status);
        return;
    }

    IOUSBInterfaceInterface300 **interface = NULL;
    HRESULT query = (*plugin)->QueryInterface(
        plugin, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300), (LPVOID)&interface);
    (*plugin)->Release(plugin);
    if (query || interface == NULL) {
        printf("  open failed: QueryInterface 0x%08x\n", (unsigned)query);
        return;
    }

    status = (*interface)->USBInterfaceOpen(interface);
    if (status != kIOReturnSuccess) {
        printf("  open failed: USBInterfaceOpen 0x%08x (%s)\n", (unsigned)status,
               status == kIOReturnExclusiveAccess ? "exclusive access" :
               status == kIOReturnBusy ? "busy" : "");
        (*interface)->Release(interface);
        return;
    }

    UInt8 endpointCount = 0;
    (*interface)->GetNumEndpoints(interface, &endpointCount);
    UInt8 inPipe = 0, outPipe = 0;
    for (UInt8 pipe = 1; pipe <= endpointCount; ++pipe) {
        UInt8 direction = 0, address = 0, type = 0, interval = 0;
        UInt16 size = 0;
        IOReturn epStatus = (*interface)->GetPipeProperties(
            interface, pipe, &direction, &address, &type, &size, &interval);
        if (epStatus != kIOReturnSuccess) continue;
        printf("  endpoint pipe %u: addr 0x%02x dir %s type %s maxPacket %u interval %u\n",
               pipe, address, direction == kUSBIn ? "IN" : "OUT",
               endpointType(type), size, interval);
        if (direction == kUSBIn) inPipe = pipe; else outPipe = pipe;
    }

    if (inPipe != 0) {
        uint8_t buffer[65536];
        UInt32 length = sizeof(buffer);
        printf("  reading IN endpoint (300 ms timeout)...\n");
        IOReturn readStatus = (*interface)->ReadPipeTO(interface, inPipe, buffer, &length, 300, 300);
        if (readStatus == kIOReturnSuccess) {
            printf("  received %u bytes: ", length);
            hexDump(buffer, length);
        } else {
            printf("  read status 0x%08x (%s)\n", (unsigned)readStatus,
                   readStatus == kIOReturnTimeout ? "timeout, no spontaneous data" :
                   readStatus == kIOUSBTransactionTimeout ? "transaction timeout" : "");
        }
    }
    if (outPipe != 0) printf("  OUT endpoint available (not written to).\n");

    (*interface)->USBInterfaceClose(interface);
    (*interface)->Release(interface);
}

static int compareInterfaceNumber(const void *a, const void *b) {
    const struct InterfaceSummary *ia = a, *ib = b;
    return (int)ia->number - (int)ib->number;
}

int main(void) {
    io_iterator_t iterator = IO_OBJECT_NULL;
    kern_return_t kr = IOServiceGetMatchingServices(
        kIOMainPortDefault, IOServiceMatching("IOUSBHostInterface"), &iterator);
    if (kr != KERN_SUCCESS) {
        fprintf(stderr, "Could not enumerate USB interfaces (0x%08x).\n", kr);
        return 1;
    }

    struct InterfaceSummary *found = NULL;
    size_t count = 0, capacity = 0;
    io_registry_entry_t service;
    while ((service = IOIteratorNext(iterator)) != IO_OBJECT_NULL) {
        if (unsignedProperty(service, CFSTR("idVendor")) != kDJIVendorID ||
            unsignedProperty(service, CFSTR("idProduct")) != kGoggles3ProductID) {
            IOObjectRelease(service);
            continue;
        }
        if (count == capacity) {
            capacity = capacity ? capacity * 2 : 8;
            found = realloc(found, capacity * sizeof(*found));
        }
        found[count].service = service;
        found[count].number = unsignedProperty(service, CFSTR("bInterfaceNumber"));
        found[count].cls = unsignedProperty(service, CFSTR("bInterfaceClass"));
        found[count].subclass = unsignedProperty(service, CFSTR("bInterfaceSubClass"));
        found[count].protocol = unsignedProperty(service, CFSTR("bInterfaceProtocol"));
        found[count].endpoints = unsignedProperty(service, CFSTR("bNumEndpoints"));
        found[count].claimed =
            IORegistryEntryCreateCFProperty(service, CFSTR("UsbExclusiveOwner"), kCFAllocatorDefault, 0) != NULL;
        ++count;
    }
    IOObjectRelease(iterator);

    if (count == 0) {
        fprintf(stderr, "No DJI Goggles 3 interface found. Is the goggles connected and unlocked?\n");
        return 2;
    }

    qsort(found, count, sizeof(*found), compareInterfaceNumber);
    printf("DJI Goggles 3 (%04x:%04x) — %zu interface(s)\n\n", kDJIVendorID, kGoggles3ProductID, count);

    for (size_t i = 0; i < count; ++i) {
        struct InterfaceSummary *iface = &found[i];
        printf("Interface %u  class 0x%02x / subclass %u / protocol %u  endpoints %u%s\n",
               iface->number, iface->cls, iface->subclass, iface->protocol, iface->endpoints,
               iface->claimed ? "  [owned by kernel driver]" : "");
        if (iface->cls == 0xFF) {
            probeVendorInterface(iface);
        } else {
            printf("  standard interface; left untouched.\n");
        }
        printf("\n");
    }

    for (size_t i = 0; i < count; ++i) IOObjectRelease(found[i].service);
    free(found);
    return 0;
}
