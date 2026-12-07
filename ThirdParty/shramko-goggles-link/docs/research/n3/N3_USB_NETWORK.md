# Goggles N3: USB networking and stock service investigation

> Historical research report. See the [knowledge-pack overview](README.md) for
> current conclusions and [source/evidence conventions](SOURCES.md) for scope.
> Past approvals and test results below apply only to the recorded sessions;
> they are not instructions or approval to run commands on another device.

Investigated 2026-11-30 on the owner's N3, firmware reported as `01.00.06.00`.
**A peer on the stock N3 USB link answered ARP for `192.168.60.2`.** The approved check
succeeded on its first request and stopped immediately. No IP application traffic, listening
service, player-control command, or live PC video has been demonstrated.

The earlier passive check found a working USB network link but no traffic. Offline analysis
then recovered `192.168.60.2` as the stock `rndis0` address. The subsequent active result
below verifies address resolution on the live link without modifying the goggles.

The subsequent approved [offline service investigation](N3_STOCK_SERVICES.md) traced
an actual FTP listener implementation, system transports, and media/player dispatch.
It found no suitable service experiment: the stock network player still lacks a traced
external source-selection operation. No additional device traffic or host configuration
change occurred. The goggles can remain powered off.

## Completed live check

The owner connected the powered-on goggles using the same USB-A to USB-C cable and
authorized inspection of cached host state and passive network observation.

- Cached product `Goggles_N3`, VID:PID `2ca3:0020`, configuration 1, and 480 Mbit/s
  enumeration matched the previous observation. Throughput was not measured.
- The USB network interface was mapped through sysfs to N3 interface 0, with `rndis_host`.
  Linux reported `UP`, `LOWER_UP`, and carrier 1. Its displayed operational state was
  `UNKNOWN`; that field did not negate the carrier indication.
- The **Ubuntu-side interface** had no IPv4 or IPv6 address, routes, or cached neighbors.
  NetworkManager reported it managed but disconnected, with no active connection profile.
  These observations do not reveal the goggles' own IP address.
- Interface counters were zero for transmitted/received packets, bytes, and errors at
  the first network snapshot (20:06:48 UTC) and the final snapshot (20:10:18 UTC).
- Incoming Ethernet capture was restricted to this interface, without promiscuous mode,
  with a 2,048-byte snapshot limit and a 256-packet cap. The final pcap is a valid 24-byte
  Ethernet capture header with **zero packet records**.
- The full cached USB report matched before and after the observation.

No test packets, DHCP request, address assignment, route change, interface activation,
USB control probe, ADB command, or video payload was sent by this diagnostic. No goggles
files, firmware, software, or settings were changed. The zero host counters also provide
evidence that the interface carried no ordinary host network traffic during the snapshots.
They do not measure USB enumeration/control traffic.

### Capture cleanup limitation

The intended 45-second capture deadline did **not** cleanly terminate the capture.
Ubuntu's tcpdump AppArmor profile rejected its initial output path inside the hidden
worktree directory; output was then redirected through the host shell. The capture
started, but the profile also rejected termination signals from the application's profile.
The timeout wrapper exited while tcpdump remained alive. A process-specific termination
helper using the existing unconfined profile stopped that verified capture process.
No AppArmor policy was edited or disabled.

The final pcap was flushed at 20:10:34 UTC, and a process inventory confirmed that no
tcpdump remained. Exact capture-start timing and final tcpdump packet/drop statistics
were not retained; this must not be reported as a successfully enforced 45-second window.
The valid empty pcap and separate kernel-counter snapshots support the limited finding
of no observed traffic. Raw local records are ignored under `work/n3/`; MAC-derived
interface names, host MAC addresses, and credentials are not published.

**Interpretation:** passive silence does not demonstrate a missing network stack, closed
ports, or the absence of a receiver. In particular, a static-address endpoint need not
advertise itself to an unconfigured host.

## Offline address evidence

The same reconstructed 0600 system image from the [firmware investigation](N3_FIRMWARE_0600.md)
was inspected read-only. It is a third-party archive matching the observed E3T build string,
not a dump of the owner's device, and DJI signatures were not authenticated.
The [evidence index](n3-usb-network-evidence.json) records hashes and function references.
No extracted script or firmware executable was run.

1. `/system/etc/device_table.json` identifies `E3T_ZV300` and declares
   `host_info.rndis0_ip = "192.168.60.2"`.
2. `dji_sys::sys_load_config_from_json` (`0x179720`) reads this file and its
   `rndis%d_ip` entries. `sys_device_read_rndis_ipconfig` (`0x199260`) retains each value.
3. `sys_uevent_init` (`0x1add90`) triggers existing RNDIS network discovery. The event
   listener (`0x1ae6c0`) classifies `rndis` network events as type 1 and queues them.
4. `device_sm_net_connect` (`0x195930`) handles that type. For interface index 0 it
   prefers an existing `dji.sys.ip` property, then the retained configuration, then
   the fallback `192.168.42.2` if neither exists.
5. `sys_device_set_ip_for_general_net` (`0x193080`) calls
   `sys_set_interface_ip` (`0x186cd0`), whose implementation constructs the interface
   address-setting command. This is evidence of shipped behavior, not a command we ran.

Addresses include Ghidra's `0x100000` load base. The function evidence establishes more
than a disconnected IP-address string, but the actual live property, interface state,
firewall rules, and successful execution of this exact internal path remain unobserved.
The subsequent ARP response confirms an answering peer at the candidate address, without
revealing the runtime property or proving how the address was configured.

`product_config.sh` sets `dji.network_service` to 0 during normal boot. This does **not**
by itself disable the separate `dji_sys` RNDIS setup traced above. The script also enables
`dji.ftpd_service`. The later [service trace](N3_STOCK_SERVICES.md#ftp-transport-and-side-effects)
established an implemented wildcard TCP listener on port 21, login, and file-transfer
dispatch. Live reachability remains unknown, and no playback operation was identified.
A banner or port scan would not resolve the missing player-control path.

## Approved ARP experiment — completed once

The owner approved the bounded address-resolution check summarized below. Before running it, the owner clarified that the
enumerated goggles were only charging. **No ARP request was sent in charging mode.** The
owner then powered on the goggles and confirmed the normal interface was visible. Fresh
cached inventory identified the new USB instance and its network interface before execution.

The run started at **2026-11-30 20:32:15.789400 UTC**:

- One 60-byte Ethernet ARP request was sent for `192.168.60.2`, with sender IP `0.0.0.0`.
- One 42-byte Ethernet frame was received: ARP reply opcode 2, sender IP `192.168.60.2`,
  and target IP `0.0.0.0`. Ethernet and ARP source MACs agreed; the target MAC matched
  the selected host interface. The reply arrived on that bound interface.
- The first matching reply stopped the exchange. No second request or follow-up command
  was sent. The transfer phase, including socket setup, took 2.334 ms; the full tool run,
  including cached preflight and postflight, took 18.093 ms. **Neither is video latency.**
- The socket closed without error. Cached USB/network identity matched afterward. Host
  addresses, routes, and neighbors were unchanged; the host interface still had no IP address.
- Kernel interface counters increased by one transmitted and one received packet, with no
  error increments. The driver-reported byte deltas were 104 TX / 28 RX; these differ from
  the raw Ethernet frame lengths and are not used to infer throughput or extra packets.

The source and private report hashes, reply fields, and validation results are retained in
[the public metadata index](n3-usb-network-evidence.json). Full reports and MAC addresses
remain under ignored `work/n3/arp-001/`. The raw-socket permission check used an unbound,
protocol-zero socket and sent/received nothing. No tcpdump process or external timeout
wrapper was used for this experiment.

### Historical tooling and bounds

The original research fork used a host raw-socket helper with cached descriptor
checks, a fixed destination, at most three ARP requests, a five-second transfer
deadline and bounded receive data. The observed run stopped at the first valid
reply and closed its socket. It did not assign a host IP, start DHCP, scan ports,
contact ADB, send a proprietary command, switch modes or transmit video.

Before that run, 16 fake-socket/fixture tests and the fork's 64-test suite passed,
along with the DUML self-check. These were historical checks of code outside
this PR; the helper, its tests and invocation instructions are not included.
No Windows video or live Goggles 3 regression follows from those results.

A peer replying for the address is not proof of a local video listener; proxy
ARP or routing can affect ownership. The later
[offline service investigation](N3_STOCK_SERVICES.md#remaining-evidence-gaps-and-next-decision)
found no qualifying source-control operation. The single completed experiment
is not authorization to repeat it or send application-level requests. The
goggles can remain powered off.
