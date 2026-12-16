# Computer Networking Fundamentals

## Network layers
The network stack separates responsibilities. IP addresses route packets between networks. TCP provides a reliable ordered byte stream; UDP sends datagrams without built-in delivery guarantees. DNS translates names to records. TLS provides encryption and server authentication for many application protocols. HTTP defines web request and response semantics.

## Addresses and ports
An IP address identifies a network interface or endpoint. A port identifies an application endpoint on a host. IPv4 uses 32-bit addresses; IPv6 uses 128-bit addresses. Loopback addresses refer to the local machine. Private address ranges are not globally routed.

## DNS
DNS maps names to records such as A, AAAA, CNAME, MX, TXT, and NS. Results may be cached according to TTL. DNS failures can be caused by incorrect records, resolver issues, caching, or network problems.

## TCP connection lifecycle
TCP establishes a connection with a handshake, transfers ordered data, and closes the connection. Flow control prevents overwhelming a receiver; congestion control responds to network conditions. Applications still need timeouts and retry logic.

## TLS and HTTPS
TLS negotiates cryptographic algorithms, authenticates the server certificate, and establishes session keys. Certificate validation matters. Do not disable certificate checks to work around deployment errors.

## Troubleshooting
Check name resolution, reachability, routing, firewall policy, port listeners, TLS certificate validity, request headers, and server logs. Use tools such as `ping`, `traceroute`, `nslookup` or `dig`, and `curl` in environments where they are available.
