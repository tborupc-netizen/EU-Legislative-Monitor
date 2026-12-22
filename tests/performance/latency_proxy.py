"""TCP proxy between the Next.js server and the local Supabase API that adds network latency.

Every burst of bytes in each direction waits ``--one-way-ms`` before it is forwarded, so one HTTP
round trip costs about twice that. A burst is data that follows a pause of more than 5 ms; large
responses are therefore not penalised per chunk. The proxy also counts HTTP requests and exposes the
count as JSON on a control port, so a measurement can report Supabase calls per navigation.

Test tooling only. It listens on loopback and never sees credentials beyond the local test stack.
"""

import argparse
import asyncio
import json
import time

METHODS = (b"GET ", b"POST ", b"HEAD ", b"PATCH ", b"PUT ", b"DELETE ", b"OPTIONS ")
STATE = {"requests": 0, "response_bytes": 0, "paths": {}}


async def pipe(src, dst, delay, upstream):
    last = 0.0
    try:
        while data := await src.read(65536):
            now = time.monotonic()
            if now - last > 0.005 and delay:
                await asyncio.sleep(delay)
            last = time.monotonic()
            if upstream and data.startswith(METHODS):
                STATE["requests"] += 1
                path = data.split(b" ", 2)[1].split(b"?", 1)[0].decode(errors="replace")
                key = "/".join(path.split("/")[:4])
                STATE["paths"][key] = STATE["paths"].get(key, 0) + 1
            if not upstream:
                STATE["response_bytes"] += len(data)
            dst.write(data)
            await dst.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            dst.close()
        except Exception:
            pass


async def main(args):
    delay = args.one_way_ms / 1000

    async def relay(reader, writer):
        try:
            up_reader, up_writer = await asyncio.open_connection(args.upstream_host, args.upstream_port)
        except OSError:
            writer.close()
            return
        await asyncio.gather(pipe(reader, up_writer, delay, True), pipe(up_reader, writer, delay, False))

    async def control(reader, writer):
        await reader.read(1024)
        body = json.dumps(STATE).encode()
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                     + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(relay, "127.0.0.1", args.listen)
    ctl = await asyncio.start_server(control, "127.0.0.1", args.control)
    async with server, ctl:
        await asyncio.gather(server.serve_forever(), ctl.serve_forever())


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--listen", type=int, default=54400)
    p.add_argument("--control", type=int, default=54401)
    p.add_argument("--upstream-host", default="127.0.0.1")
    p.add_argument("--upstream-port", type=int, default=54321)
    p.add_argument("--one-way-ms", type=float, default=0)
    asyncio.run(main(p.parse_args()))
