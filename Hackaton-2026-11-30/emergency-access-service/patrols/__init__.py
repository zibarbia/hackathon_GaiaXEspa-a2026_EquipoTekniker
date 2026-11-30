from pathlib import Path
from eunomia.ext import ComposeService, Extension, agent
from .publish import publish

backends = ComposeService(
    "patrols-backend", Path(__file__).parent / "service/docker-compose.yaml",
    ports=(1512,), label="Simulated police patrol data", start_hint="eunomia patrols up",
)


class Patrols(Extension):
    name = "patrols"
    help = "Simulated police patrol provider for the emergency access service"

    def commands(self, parser, actions):
        actions.add_parser("up").set_defaults(run=lambda args: backends.up() or 0)
        actions.add_parser("down").set_defaults(run=lambda args: backends.down() or 0)
        command = actions.add_parser("publish")
        command.add_argument("provider", choices=["police"])
        command.set_defaults(run=lambda args: publish(agent(args.provider)))

    def services(self):
        return [backends]


extension = Patrols()
