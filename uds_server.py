#!/usr/bin/env python3
"""
Standalone UDS server — for testing the client side without running nanobot.

Simulates what nanobot's UDS channel does: listens on a Unix socket,
receives NDJSON messages, prints them, and sends a mock reply.

Usage:
    python uds_server.py                      # listen on /tmp/nanobot_uds.sock
    python uds_server.py --socket /tmp/test.sock
    python uds_server.py --no-reply           # don't send automatic replies
"""

import argparse
import asyncio
import json
import os
import signal
import sys
from datetime import datetime


DEFAULT_SOCKET = "/tmp/nanobot_uds.sock"
BOLD  = "\033[1m"
GREEN = "\033[32m"
CYAN  = "\033[36m"
RESET = "\033[0m"


class StandaloneUdsServer:
    def __init__(self, socket_path: str, auto_reply: bool = True):
        self.socket_path = socket_path
        self.auto_reply = auto_reply
        self._server: asyncio.Server | None = None
        self._clients: int = 0

    async def start(self) -> None:
        if os.path.exists(self.socket_path):
            os.unlink(self.socket_path)

        self._server = await asyncio.start_unix_server(
            self._handle_client,
            path=self.socket_path,
        )
        print(f"{BOLD}[UDS Server]{RESET} Listening on {CYAN}{self.socket_path}{RESET}")
        print(f"             Auto-reply: {self.auto_reply}")
        print(f"             Ctrl-C to stop\n")

        async with self._server:
            await self._server.serve_forever()

    async def stop(self) -> None:
        if self._server and self._server.is_serving():
            self._server.close()
            await self._server.wait_closed()
        try:
            os.unlink(self.socket_path)
        except OSError:
            pass
        print("\n[server stopped]")

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        self._clients += 1
        client_num = self._clients
        ts = datetime.now().strftime("%H:%M:%S")
        print(f"{ts} {GREEN}[client #{client_num} connected]{RESET}")

        try:
            async for raw in reader:
                line = raw.strip()
                if not line:
                    continue

                ts = datetime.now().strftime("%H:%M:%S")

                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    print(f"{ts} [#{client_num}] {BOLD}RAW{RESET}: {line.decode()!r}")
                    continue

                sender_id = data.get("sender_id", "?")
                chat_id   = data.get("chat_id", "?")
                content   = data.get("content", "")
                metadata  = data.get("metadata", {})

                print(
                    f"{ts} {BOLD}[#{client_num}]{RESET} "
                    f"sender={sender_id} chat={chat_id}\n"
                    f"       content: {content}"
                )
                if metadata:
                    print(f"       metadata: {json.dumps(metadata, ensure_ascii=False)}")

                if self.auto_reply:
                    reply = {
                        "chat_id": chat_id,
                        "content": f"[mock reply] 收到消息：{content[:50]}",
                    }
                    writer.write((json.dumps(reply, ensure_ascii=False) + "\n").encode())
                    await writer.drain()
                    print(f"       {CYAN}→ sent reply{RESET}")

        except asyncio.IncompleteReadError:
            pass
        except Exception as exc:
            print(f"[#{client_num}] error: {exc}")
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass
            ts = datetime.now().strftime("%H:%M:%S")
            print(f"{ts} {GREEN}[client #{client_num} disconnected]{RESET}")


async def run(socket_path: str, auto_reply: bool) -> None:
    server = StandaloneUdsServer(socket_path, auto_reply)
    stop_event = asyncio.Event()

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop_event.set)

    server_task = asyncio.create_task(server.start())
    await stop_event.wait()
    server_task.cancel()
    try:
        await server_task
    except asyncio.CancelledError:
        pass
    await server.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description="Standalone UDS test server")
    parser.add_argument("--socket", default=DEFAULT_SOCKET, help=f"Socket path (default: {DEFAULT_SOCKET})")
    parser.add_argument("--no-reply", action="store_true", help="Disable automatic mock replies")
    args = parser.parse_args()

    try:
        asyncio.run(run(args.socket, not args.no_reply))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
