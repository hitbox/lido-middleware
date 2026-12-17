import logging
import os

from marshmallow.exceptions import MarshmallowError

from extradata import ExtradataError
from lido import LIDOWeightBalanceMessage

from .exceptions import ExtractError

logger = logging.getLogger(__name__)

def log_marshmallow_error(marshmallow_error, logfunc):
    # Prettier line-based output for marshmallow.ValidationError
    # exceptions, with the data that failed.
    # Print the original in case the prettier output loses something.
    # key, [<validation error>, ...]
    for key, error_messages in marshmallow_error.messages.items():
        for errmsg in error_messages:
            logfunc(errmsg)

class Runner:
    """
    Lido weight and balance configuration runner.
    """

    # format for how messages get logged, nothing to do with processing or extracting.
    message_fmt = '{0.date:%Y-%m-%d %H:%M:%S} subject={0.subject!r}'.format

    def __init__(self, message_fmt=None):
        self.message_fmt = message_fmt or self.message_fmt

    def process_aircraft_registration_airline_mapping(self, mapping):
        # optional config overrides aircraft registration to airline mapping
        # this way, in configuration, one can hit a database for current data
        # instead of relying on a file or some such.
        import extradata
        extradata.aircraftregistration = mapping
        logger.debug(
            'extradata.aircraftregistration configured with %s', mapping)

    def process_message(self, message, config):
        logger.debug('processing message %s', self.message_fmt(message))
        # return values
        try:
            extract_data = config.message_processor(message)
            if extract_data is None:
                logger.debug('extra_data is None for message=%s', message)
                return
        except ExtractError as e:
            if config.raise_exc:
                raise
            logger.exception(e)
        else:
            logger.debug('extract_data: %s', extract_data)
            try:
                loadplan = config.schema.load(extract_data)
            except MarshmallowError as marshmallow_error:
                if config.raise_exc:
                    raise
                logger.exception(marshmallow_error)
                if hasattr(marshmallow_error, 'messages'):
                    log_marshmallow_error(marshmallow_error, logger.error)
            except ExtradataError as extract_error:
                if raise_exc:
                    raise
                logger.exception('An exception occurred')
            else:
                logger.debug('loadplan loaded from schema')
                lido_message = message_class(loadplan)
                if lido_message is None:
                    logger.debug('%s(%s) returned none', message_class, loadplan)
                else:
                    logger.debug('lido_message created')
                    try:
                        output.write(lido_message)
                    except TypeError:
                        # IDK this is pissing me off!
                        return
                    else:
                        message_archive.save(message)
                        logger.info(
                            'message processed and archived %s',
                            self.message_fmt(message),
                        )

    def run_from_config(self, config):
        """
        Normal run as configured from Python file.
        """
        self.run(config)

    def run_stepped(self, config):
        """
        Run in steps with explicitly passed values for use in apps that want this control.
        """
        schema = config.schema_class()
        for message in config.source.itermessages():
            if not config.message_filter.filter(message):
                logger.info('message excluded by filter: %s', self.message_fmt(message))
                continue
            step_result = self.process_message(message, config)
            if step_result:
                yield step_result

    def run(self, config):
        """
        Full run return list of results with explicitly passed in objects.
        """
        if config.airline_mapping:
            self.process_aircraft_registration_airline_mapping(config.airline_mapping)
        generator = self.run_stepped(config)
        results = []
        for step_result in generator:
            if step_result is not None:
                results.append(step_result)
        return results
