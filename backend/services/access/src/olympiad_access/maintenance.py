import argparse
from asyncio import run

from olympiad_access.services.maintenance import purge_sessions, retire_permission
from olympiad_runtime.config import Settings
from olympiad_runtime.repositories.database import build_engine


async def execute(args: argparse.Namespace) -> None:
    engine = build_engine(Settings().connection_url)
    try:
        if args.command == "purge-sessions":
            print(await purge_sessions(engine))
        else:
            print(await retire_permission(engine, args.service, args.code))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("purge-sessions")
    retire = commands.add_parser("retire-permission")
    retire.add_argument("service")
    retire.add_argument("code")
    run(execute(parser.parse_args()))


if __name__ == "__main__":
    main()
