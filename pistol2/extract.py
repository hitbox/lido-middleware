"""
Extract string data from Pistol message. Nothing but None and strings should
come out of here.
"""
import argparse
import json
import logging

from pprint import pprint

from run.exceptions import ExtractError

from .regex import ad_line_re
from .regex import airline_and_flight_number_re
from .regex import config_line_re
from .regex import dense_line_re1
from .regex import dense_line_re2
from .regex import destination_iata_or_icao_re
from .regex import detail_weight_line_re
from .regex import end_line_re
from .regex import main_deck_header
from .regex import other_weight_line_re
from .regex import payload_line_re
from .regex import pistol_metadata_re
from .regex import si_line_re
from .regex import souls_onboard_re
from .regex import spaces_re
from .regex import tape_line_re

logger = logging.getLogger(__name__)

class PistolExtractError(ExtractError):

    def __init__(self, errmsg, line=None):
        self.errmsg = errmsg
        self.line = line
        super().__init__(errmsg)


def _weights_and_config_data(lines_iter, color_code):
    """
    Return weights and configuration data as tuple weights_data, config_data.
    """
    # find header for weights and configuration
    maxtries = 1000
    header = ['WGT', 'WGT', 'FWD', 'CG', '%MAC', 'AFT', 'CONFIG']
    # add the color code split exactly like the lines will be
    header.extend(spaces_re.split(color_code))
    for tries, line in enumerate(lines_iter, start=1):
        # replace runs of spaces with a single space
        items = spaces_re.split(line)[:len(header)]
        if items == header:
            # found header for weights and other config info
            break
        elif tries == maxtries:
            logger.warning('Unable to find weights header line')
            return
    # split on column index
    config_header_index = line.index('CONFIG  ')
    weight_lines = []
    config_lines = []
    other_weight_lines = []
    while True:
        line = next(lines_iter)
        if line.startswith('Fuel Wing Wt'):
            other_weight_lines.append(line)
            break
        weight_part = line[:config_header_index].strip()
        config_part = line[config_header_index:].strip()
        if not (weight_part or config_part):
            logger.warning('Unable to parse weight or config parts from line %r', line)
            return
        if weight_part:
            weight_lines.append(weight_part)
        if config_part:
            config_lines.append(config_part)
    # consume other weight lines until start of main deck report
    for line in lines_iter:
        if main_deck_header.match(line):
            break
        other_weight_lines.append(line)
    # pull detail weight lines data
    weights_data = []
    for weight_line in weight_lines:
        match = detail_weight_line_re.match(weight_line)
        if not match:
            logger.warning(
                'Unable to parse detail weight line, %r',
                weight_line)
            return
        weights_data.append(match.groupdict())
    # pull other weight lines data
    for other_weight_line in other_weight_lines:
        # normal, original processing one weight name and value pair per line
        match = other_weight_line_re.match(other_weight_line)
        if not match:
            logger.warning(
                'Unable to parse other weight line, %r',
                other_weight_line)
            return
        weights_data.append(match.groupdict())
    # pull config lines data
    config_data = []
    for config_line in config_lines:
        match = config_line_re.match(config_line)
        if not match:
            logger.warning(
                'Unable to parse aircraft config line, %r',
                config_line)
            return
        config_data.append({k.strip(): v.strip() for k, v in match.groupdict().items()})
    return (weights_data, config_data)

def loadplan_from_lines(lines):
    """
    :param lines: list of lines excluding the newlines.
    """
    # this function takes the strategy of reading the lines in an expected
    # order, with some being optional.
    loadplan_data = dict()
    lines_iter = iter(lines)

    # extract load planner
    line = next(lines_iter)
    if not line.startswith('LP '):
        logger.warning("Load planner line not found, expected starts with 'LP ': %s", line)
        return
    loadplan_data['load_planner'] = line[3:]

    # newlines can appear inside, what should be, the load planner line.
    maxtries = 3
    for tries, line in enumerate(lines_iter, start=1):
        if line == 'MVT':
            break
        elif tries == maxtries:
            logger.warning(
                'Unable to process LP line, failed looking for MVT line.'
                ' maxtries=%s, line=%r',
                maxtries,
                line,
            )
            return
        loadplan_data['load_planner'] += line
    else:
        logger.warning(
            'Unable to process LP line, lines exhausted before found, looking for MVT line.'
        )
        return

    line = next(lines_iter)
    match = dense_line_re1.match(line)
    if not match:
        logger.warning('no match %r first dense line %r', dense_line_re1, line)
        return
    loadplan_data.update(match.groupdict())

    # Split airline and flight number
    # NOTE: "company" and "airline" are interchangeable here.
    company_and_flight_number1 = loadplan_data['company_and_flight_number1']
    match = airline_and_flight_number_re.match(company_and_flight_number1)
    if match:
        loadplan_data.update(match.groupdict())
    else:
        logger.warning(
            'Unable to split line company_and_flight_number1=%s',
            company_and_flight_number1,
        )

    # ATD: Actual Time of Departure
    # FL171.docx says this is an "Aircraft Registration" section.
    line = next(lines_iter)
    match = ad_line_re.match(line)
    if not match:
        # try to be specific about not matching
        if (
            not destination_iata_or_icao_re.match(line[-3:])
            and
            not destination_iata_or_icao_re.match(line[-4:])
        ):
            errmsg = 'AD line missing destination station %s'
        else:
            errmsg = 'unmatched AD line %s'
        logger.warning(errmsg, line)
        return
    loadplan_data.update(match.groupdict())

    # this seems to be a summary of total weight and number of ulds
    line = next(lines_iter)
    match = payload_line_re.match(line)
    if not match:
        logger.warning('unmatched PL line %r', line)
        return
    loadplan_data.update(match.groupdict())

    # Souls on Board
    line = next(lines_iter)
    match = souls_onboard_re.match(line)
    if not match:
        logger.warning('unmatched SOB line %r', line)
        return
    loadplan_data.update(match.groupdict())

    # NOTOC: optional line
    line = next(lines_iter)
    if line == ' Look for NOTOC.':
        line = next(lines_iter)

    if not line.startswith('CPM'):
        logger.warning('Error, expected CPM on line %s', line)
        return

    #  flight number, day, aircraft registration, color code
    line = next(lines_iter)
    match = dense_line_re2.match(line)
    if not match:
        logger.warning('no match second dense line %r', line)
        return
    loadplan_data.update(match.groupdict())

    # skip past the list of positions and weights
    for line in lines_iter:
        if not line.startswith('-'):
            break

    # using line from loop above
    match = si_line_re.match(line)
    if not match:
        logger.warning('no match %r SI line %r', si_line_re, line)
        return
    loadplan_data.update(match.groupdict())

    # find tape line
    maxtries = 5
    for tries, line in enumerate(lines_iter, start=1):
        if tape_line_re.match(line):
            break
        elif tries == maxtries:
            logger.warning('Unable to find tape line after %s attempts, last line %s', maxtries, line)
            return

    # pistol and print meta data
    line = next(lines_iter)
    match = pistol_metadata_re.match(line)
    if not match:
        logger.warning('Unable to parse pistol metadata line %r', line)
        return
    # pistol_version, computer, print_time_local, print_time_gmt
    loadplan_data.update(match.groupdict())

    # redundant info of flight, tail and station
    line = next(lines_iter)
    if not line.startswith('Load Plan '):
        logger.warning('Expected "Load Plan " line instead %s', line)
        return

    weights_and_config_data = _weights_and_config_data(lines_iter, loadplan_data['color_code'])
    if weights_and_config_data is None:
        raise PistolExtractError('Unable to extract weights and config data')
    weights_data, config_data = weights_and_config_data
    loadplan_data['weights'] = weights_data
    loadplan_data['aircraft_configurations'] = config_data

    # find the end
    maxtries = 1000
    for tries, line in enumerate(lines_iter, start=1):
        if end_line_re.match(line):
            # good, we are done.
            break
        elif tries == maxtries:
            logger.warning(
                'Unable to find end line after %s attempts, last line: %r',
                maxtries,
                line,
            )
            return

    return loadplan_data

def loadplan_from_text(text):
    """
    Pull data out of pistol text message, prepared for conversion to data types
    by schema.
    """
    return loadplan_from_lines(text.splitlines())

def loadplan_from_message(message):
    """
    Loadplan data from email message. Adds message data too.
    """
    loadplan_data = loadplan_from_text(message.body)
    if loadplan_data is not None:
        loadplan_data['message_to'] = message.to
        loadplan_data['message_from'] = message.from_
        return loadplan_data

def cli_from_text(source):
    """
    Extract strings from message body in a file.
    """
    with open(source) as text_file:
        data = loadplan_from_text(text_file.read())
        pprint(data)

def cli_from_json(source):
    with open(source) as json_file:
        data = json.load(json_file)
        loadplan = loadplan_from_text(data['body'])
        pprint(loadplan)

def main(argv=None):
    """
    Extract/scrape PSTL W/B data from email body or whole email messages.
    """
    parser = argparse.ArgumentParser(description=main.__doc__)
    subparsers = parser.add_subparsers(required=True)
    # from_text
    sp = subparsers.add_parser('from_text', help=cli_from_text.__doc__)
    sp.add_argument('source')
    sp.set_defaults(func=cli_from_text)
    # from_json
    sp = subparsers.add_parser('from_json', help=cli_from_json.__doc__)
    sp.add_argument('source')
    sp.set_defaults(func=cli_from_json)

    args = parser.parse_args(argv)

    func = args.func
    del args.func
    func(**vars(args))

if __name__ == '__main__':
    main()
