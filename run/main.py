import argparse
import code
import logging.config
import time

from pathlib import Path

from .config import pyfile_config
from .run import Runner

def main(argv=None):
    """
    Command line interface to `run.run`.
    """
    parser = argparse.ArgumentParser(description=run.__doc__, prog='run')
    parser.add_argument('config_pyfile', type=Path)
    parser.add_argument(
        '--shell',
        action='store_true',
        help='Interactive shell after configured.')
    parser.add_argument(
        '--raise-exc',
        action = 'store_true',
        help = 'Raise instead of logging exceptions.')
    args = parser.parse_args(argv)

    # do logging in config or this takes over
    logging.basicConfig(level=logging.INFO, style='{')
    logger = logging.getLogger(__name__)

    conf = pyfile_config(args.config_pyfile)

    runner = Runner()

    if args.shell:
        code.interact(local=conf)
    else:
        try:
            runner.run_from_config(conf, raise_exc=args.raise_exc)
        except:
            if args.raise_exc:
                raise
            logger.exception('An exception occurred')
