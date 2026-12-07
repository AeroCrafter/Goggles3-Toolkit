// g3-duml-adb — native DUML ADB-enable scan for DJI Goggles 3 over IOKit.
//
// Finds the goggles' MI04 vendor-bulk function (2ca3:0020, iface ff/43/01,
// bulk OUT 0x04 / IN 0x85), then transmits the DUML v1 scan known to enable
// the debug/ADB command path:
//
//   [55][len][crc8][2a][1b][seq u16][40][07][60..6f][payload=01][crc16]
//
// A USB disconnect mid-scan is the success signal: the goggles re-enumerate
// with an `adb` interface. No firmware or partition is written.
//
// Exit codes: 0 = scan transmitted / device detached (check `adb devices`);
//             1 = DUML interface not found (already in ADB mode, or another
//                 program such as DJI Assistant 2 holds the interface);
//             2 = could not open/claim the interface.
//
// Protocol credit: DUML v1 framing and the 07/60..6f debug scan were
// established by the MIT-licensed OpenDJI project (LAP87/OpenDJI); this is an
// independent IOKit re-implementation of the host side.

#include <CoreFoundation/CoreFoundation.h>
#include <IOKit/IOKitLib.h>
#include <IOKit/IOCFPlugIn.h>
#include <IOKit/usb/IOUSBLib.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { kDJIVendorID = 0x2CA3, kGogglesProductID = 0x0020 };
enum { kHostAddr = 0x2A, kTarget = 0x1B, kCmdSet = 0x07, kAck = 0x40 };
enum { kEpOut = 0x04, kEpIn = 0x85 };

static const uint8_t kCrc8Table[256] = {
    0x00,0x5e,0xbc,0xe2,0x61,0x3f,0xdd,0x83,0xc2,0x9c,0x7e,0x20,0xa3,0xfd,0x1f,0x41,
    0x9d,0xc3,0x21,0x7f,0xfc,0xa2,0x40,0x1e,0x5f,0x01,0xe3,0xbd,0x3e,0x60,0x82,0xdc,
    0x23,0x7d,0x9f,0xc1,0x42,0x1c,0xfe,0xa0,0xe1,0xbf,0x5d,0x03,0x80,0xde,0x3c,0x62,
    0xbe,0xe0,0x02,0x5c,0xdf,0x81,0x63,0x3d,0x7c,0x22,0xc0,0x9e,0x1d,0x43,0xa1,0xff,
    0x46,0x18,0xfa,0xa4,0x27,0x79,0x9b,0xc5,0x84,0xda,0x38,0x66,0xe5,0xbb,0x59,0x07,
    0xdb,0x85,0x67,0x39,0xba,0xe4,0x06,0x58,0x19,0x47,0xa5,0xfb,0x78,0x26,0xc4,0x9a,
    0x65,0x3b,0xd9,0x87,0x04,0x5a,0xb8,0xe6,0xa7,0xf9,0x1b,0x45,0xc6,0x98,0x7a,0x24,
    0xf8,0xa6,0x44,0x1a,0x99,0xc7,0x25,0x7b,0x3a,0x64,0x86,0xd8,0x5b,0x05,0xe7,0xb9,
    0x8c,0xd2,0x30,0x6e,0xed,0xb3,0x51,0x0f,0x4e,0x10,0xf2,0xac,0x2f,0x71,0x93,0xcd,
    0x11,0x4f,0xad,0xf3,0x70,0x2e,0xcc,0x92,0xd3,0x8d,0x6f,0x31,0xb2,0xec,0x0e,0x50,
    0xaf,0xf1,0x13,0x4d,0xce,0x90,0x72,0x2c,0x6d,0x33,0xd1,0x8f,0x0c,0x52,0xb0,0xee,
    0x32,0x6c,0x8e,0xd0,0x53,0x0d,0xef,0xb1,0xf0,0xae,0x4c,0x12,0x91,0xcf,0x2d,0x73,
    0xca,0x94,0x76,0x28,0xab,0xf5,0x17,0x49,0x08,0x56,0xb4,0xea,0x69,0x37,0xd5,0x8b,
    0x57,0x09,0xeb,0xb5,0x36,0x68,0x8a,0xd4,0x95,0xcb,0x29,0x77,0xf4,0xaa,0x48,0x16,
    0xe9,0xb7,0x55,0x0b,0x88,0xd6,0x34,0x6a,0x2b,0x75,0x97,0xc9,0x4a,0x14,0xf6,0xa8,
    0x74,0x2a,0xc8,0x96,0x15,0x4b,0xa9,0xf7,0xb6,0xe8,0x0a,0x54,0xd7,0x89,0x6b,0x35,
};

// DJI DUML v1 CRC16: reflected poly 0x8408, seed 0x3692 (same as the
// published OpenDJI/ toolya table).  Table is generated at startup.
static uint16_t kCrc16Table[256];
static int kCrc16Ready = 0;

static void initCrc16(void) {
    for (int i = 0; i < 256; i++) {
        uint16_t t = (uint16_t)i;
        for (int b = 0; b < 8; b++)
            t = (t & 1) ? (uint16_t)((t >> 1) ^ 0x8408u) : (uint16_t)(t >> 1);
        kCrc16Table[i] = t;
    }
    kCrc16Ready = 1;
}

static uint16_t crc16(const uint8_t *data, size_t len) {
    if (!kCrc16Ready) initCrc16();
    uint16_t crc = 0x3692;
    for (size_t i = 0; i < len; i++)
        crc = (uint16_t)(kCrc16Table[(crc ^ data[i]) & 0xFF] ^ (crc >> 8));
    return crc;
}

static uint8_t crc8(const uint8_t *data, size_t len) {
    uint8_t crc = 0x77;
    for (size_t i = 0; i < len; i++) crc = kCrc8Table[crc ^ data[i]];
    return crc;
}

static size_t buildFrame(uint8_t *out, const uint8_t *body, size_t bodyLen) {
    size_t total = bodyLen + 6;
    out[0] = 0x55;
    out[1] = (uint8_t)(total & 0xFF);
    out[2] = (uint8_t)(((total >> 8) & 0x03) | 0x04);
    out[3] = crc8(out, 3);
    memcpy(out + 4, body, bodyLen);
    uint16_t c = crc16(out, 4 + bodyLen);
    out[4 + bodyLen] = (uint8_t)(c & 0xFF);
    out[5 + bodyLen] = (uint8_t)(c >> 8);
    return total;
}

static uint32_t numberProperty(io_registry_entry_t service, CFStringRef key) {
    CFTypeRef value = IORegistryEntryCreateCFProperty(service, key, kCFAllocatorDefault, 0);
    uint32_t result = UINT32_MAX;
    if (value != NULL) {
        if (CFGetTypeID(value) == CFNumberGetTypeID())
            CFNumberGetValue((CFNumberRef)value, kCFNumberSInt32Type, &result);
        CFRelease(value);
    }
    return result;
}

static int probeLoop(void) {
    io_iterator_t iterator = IO_OBJECT_NULL;
    kern_return_t kr = IOServiceGetMatchingServices(
        kIOMainPortDefault, IOServiceMatching("IOUSBHostInterface"), &iterator);
    if (kr != KERN_SUCCESS) return 1;

    io_service_t match = IO_OBJECT_NULL, service;
    while ((service = IOIteratorNext(iterator)) != IO_OBJECT_NULL) {
        uint32_t vid = numberProperty(service, CFSTR("idVendor"));
        uint32_t pid = numberProperty(service, CFSTR("idProduct"));
        uint32_t number = numberProperty(service, CFSTR("bInterfaceNumber"));
        uint32_t cls = numberProperty(service, CFSTR("bInterfaceClass"));
        uint32_t sub = numberProperty(service, CFSTR("bInterfaceSubClass"));
        uint32_t proto = numberProperty(service, CFSTR("bInterfaceProtocol"));
        if (vid == kDJIVendorID && pid == kGogglesProductID && number == 4 &&
            cls == 0xFF && sub == 0x43 && proto == 0x01 && match == IO_OBJECT_NULL) {
            match = service;
        } else {
            IOObjectRelease(service);
        }
    }
    IOObjectRelease(iterator);
    if (match == IO_OBJECT_NULL) return 1;

    IOCFPlugInInterface **plugin = NULL;
    SInt32 score = 0;
    kr = IOCreatePlugInInterfaceForService(match, kIOUSBInterfaceUserClientTypeID,
                                           kIOCFPlugInInterfaceID, &plugin, &score);
    IOObjectRelease(match);
    if (kr != kIOReturnSuccess || plugin == NULL) return 2;

    IOUSBInterfaceInterface300 **iface = NULL;
    HRESULT query = (*plugin)->QueryInterface(
        plugin, CFUUIDGetUUIDBytes(kIOUSBInterfaceInterfaceID300), (LPVOID *)&iface);
    (*plugin)->Release(plugin);
    if (query != S_OK || iface == NULL) return 2;

    kr = (*iface)->USBInterfaceOpen(iface);
    if (kr == kIOReturnExclusiveAccess || kr == kIOReturnBusy) {
        IOReturn seize = (*iface)->USBInterfaceOpenSeize(iface);
        if (seize == kIOReturnSuccess) kr = kIOReturnSuccess;
    }
    if (kr != kIOReturnSuccess) {
        (*iface)->Release(iface);
        return 2;
    }

    UInt8 epCount = 0, outPipe = 0, inPipe = 0;
    (*iface)->GetNumEndpoints(iface, &epCount);
    for (UInt8 pipe = 1; pipe <= epCount; pipe++) {
        UInt8 dir = 0, addr = 0, type = 0, interval = 0;
        UInt16 maxPacket = 0;
        if ((*iface)->GetPipeProperties(iface, pipe, &dir, &addr, &type, &maxPacket, &interval) !=
            kIOReturnSuccess)
            continue;
        if (addr == kEpOut && dir == kUSBOut) outPipe = pipe;
        if (addr == kEpIn && dir == kUSBIn) inPipe = pipe;
    }
    if (outPipe == 0) {
        fprintf(stderr, "DUML OUT endpoint 0x%02x not found\n", kEpOut);
        (*iface)->USBInterfaceClose(iface);
        (*iface)->Release(iface);
        return 2;
    }
    printf("DUML pipe: iface MI4 OUT 0x%02x IN 0x%02x\n", kEpOut, kEpIn);
    fflush(stdout);

    int sent = 0, detached = 0;
    for (int i = 0; i < 0x10; i++) {
        uint8_t body[7];
        uint16_t seq = (uint16_t)(0x2711 + i);
        body[0] = kHostAddr;
        body[1] = kTarget;
        body[2] = (uint8_t)(seq & 0xFF);
        body[3] = (uint8_t)(seq >> 8);
        body[4] = kAck;
        body[5] = kCmdSet;
        body[6] = (uint8_t)(0x60 + i);
        uint8_t payload = 0x01;
        uint8_t frame[32];
        uint8_t full[8 + 1];
        memcpy(full, body, 7);
        full[7] = payload;
        size_t len = buildFrame(frame, full, 8);
        UInt32 written = 0;
        IOReturn wr = (*iface)->WritePipeTO(iface, outPipe, frame, (UInt32)len, 1000, 1000);
        if (wr != kIOReturnSuccess) {
            printf("device stopped responding after 07/%02x (%s) — expected success signal\n",
                   0x60 + i, wr == kIOReturnNotResponding ? "not responding" : "USB error");
            detached = 1;
            break;
        }
        sent++;
        printf("sent 07/%02x\n", 0x60 + i);
        fflush(stdout);
        if (inPipe != 0) {
            uint8_t reply[512];
            UInt32 replyLen = sizeof(reply);
            (*iface)->ReadPipeTO(iface, inPipe, reply, &replyLen, 200, 200);
        }
        usleep(200 * 1000);
    }
    if (!detached) printf("scan finished without a disconnect (%d packets sent)\n", sent);
    (*iface)->USBInterfaceClose(iface);
    (*iface)->Release(iface);
    return 0;
}

// Is a DJI Goggles 3 USB device present at all (stock DUML mode or ADB mode)?
// Used by the host app to auto-install once the cable is plugged.
static int presence(void) {
    io_iterator_t iterator = IO_OBJECT_NULL;
    kern_return_t kr = IOServiceGetMatchingServices(
        kIOMainPortDefault, IOServiceMatching("IOUSBHostDevice"), &iterator);
    if (kr != KERN_SUCCESS) return 1;
    io_service_t service;
    int found = 0;
    while ((service = IOIteratorNext(iterator)) != IO_OBJECT_NULL) {
        if (numberProperty(service, CFSTR("idVendor")) == kDJIVendorID &&
            numberProperty(service, CFSTR("idProduct")) == kGogglesProductID) {
            found = 1;
        }
        IOObjectRelease(service);
    }
    IOObjectRelease(iterator);
    return found ? 0 : 1;
}

// All 16 scan frames must match the reference host implementation byte-for-byte
// (generated from the MIT OpenDJI adb_enable.py reference dry-run).
static int selftestAll(void) {
    static const char *want[16] = {
        "550e04662a1b11274007600154fa", "550e04662a1b122740076101f1ef",
        "550e04662a1b132740076201b2c1", "550e04662a1b142740076301bbc4",
        "550e04662a1b152740076401988d", "550e04662a1b1627400765013d98",
        "550e04662a1b1727400766017eb6", "550e04662a1b1827400767012f92",
        "550e04662a1b192740076801cc15", "550e04662a1b1a27400769016900",
        "550e04662a1b1b2740076a012a2e", "550e04662a1b1c2740076b01232b",
        "550e04662a1b1d2740076c010062", "550e04662a1b1e2740076d01a577",
        "550e04662a1b1f2740076e01e659", "550e04662a1b202740076f0167ba",
    };
    for (int i = 0; i < 16; i++) {
        uint8_t body[8] = {kHostAddr, kTarget, (uint8_t)((0x2711 + i) & 0xFF),
                           (uint8_t)((0x2711 + i) >> 8), kAck, kCmdSet,
                           (uint8_t)(0x60 + i), 0x01};
        uint8_t frame[32];
        size_t len = buildFrame(frame, body, sizeof body);
        char hex[64];
        for (size_t k = 0; k < len; k++) snprintf(hex + 2 * k, 3, "%02x", frame[k]);
        if (strcmp(hex, want[i]) != 0) {
            fprintf(stderr, "frame %02x mismatch: got %s want %s\n", 0x60 + i, hex, want[i]);
            return 1;
        }
    }
    printf("selftest-all ok (16/16 frames)\n");
    return 0;
}

static int selftest(void) {
    uint8_t body[8] = {kHostAddr, kTarget, 0x11, 0x27, kAck, kCmdSet, 0x64, 0x01};
    uint8_t frame[32];
    size_t len = buildFrame(frame, body, sizeof body);
    // Expected vector from the proven DUML ADB-enable packet.
    static const uint8_t want[] = {0x55,0x0e,0x04,0x66,0x2a,0x1b,0x11,0x27,
                                   0x40,0x07,0x64,0x01,0x34,0x9d};
    if (len != sizeof want || memcmp(frame, want, len) != 0) {
        fprintf(stderr, "selftest FAILED: got ");
        for (size_t i = 0; i < len; i++) fprintf(stderr, "%02x", frame[i]);
        fprintf(stderr, "\n");
        return 1;
    }
    printf("selftest ok\n");
    return 0;
}

int main(int argc, char **argv) {
    if (argc > 1 && strcmp(argv[1], "--selftest") == 0) return selftest();
    if (argc > 1 && strcmp(argv[1], "--selftest-all") == 0) return selftestAll();
    if (argc > 1 && strcmp(argv[1], "--presence") == 0) return presence();
    int rc = probeLoop();
    if (rc == 1) {
        fprintf(stderr, "DUML interface not found: goggles may already be in ADB mode, "
                        "disconnected, or DJI Assistant 2 is holding the interface\n");
    } else if (rc == 2) {
        fprintf(stderr, "could not open the DUML interface (exclusive access?)\n");
    }
    return rc;
}
