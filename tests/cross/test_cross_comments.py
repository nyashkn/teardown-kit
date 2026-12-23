"""`cross comments` and `cross learning`: the pipeline's guards, and that both commands parse."""

import argparse

from teardown_kit.cross import cli
from teardown_kit.cross.comments import selftest


def test_the_guards_of_the_comments_pipeline_hold():
    selftest.main()


def test_the_comments_and_learning_commands_parse():
    ap = argparse.ArgumentParser()
    cli.register(ap.add_subparsers(dest="cmd"))
    for line in (
        "cross comments collect apps uworld",
        "cross comments judge run --dry",
        "cross comments build",
        "cross comments check",
        "cross comments check draw",
        "cross comments selftest",
        "cross learning build --relock",
        "cross learning check",
    ):
        assert ap.parse_args(line.split()).func
