from pathlib import Path

from eunomia.ext import ComposeService, Extension, agent

from . import publish


HERE = Path(__file__).resolve().parent


backends = ComposeService(
    "emergency-backends",
    HERE / "service" / "docker-compose.yaml",
    ports=(1510, 1511),
    label="AEMET and UME simulated backends",
    start_hint="eunomia emergency up",
)


class Emergency(Extension):

    name = "emergency"

    help = "Emergency management data space"


    def commands(self, parser, actions):

        # Start simulated data providers
        up = actions.add_parser(
            "up",
            help="Start AEMET and UME backends"
        )

        up.set_defaults(
            run=lambda args: backends.up() or 0
        )

        # Remove simulated data providers
        down = actions.add_parser(
            "down",
            help="Remove emergency backends"
        )

        down.set_defaults(
            run=lambda args: backends.down() or 0
        )

        # Publish provider datasets
        pub = actions.add_parser(
            "publish",
            help="Publish provider datasets"
        )

        pub.add_argument(
            "provider",
            choices=["aemet", "ume"]
        )

        pub.set_defaults(
            run=lambda args: publish.publish(
                agent(args.provider)
            )
        )


    def services(self):

        return [backends]


extension = Emergency()