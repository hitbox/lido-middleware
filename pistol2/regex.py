import re

from units import valid_weight_units_pattern

from .const import VALID_CONFIG_NAME_PATTERNS
from .const import VALID_DETAIL_WEIGHT_NAMES
from .const import VALID_OTHER_WEIGHT_NAMES

payload_line_re = re.compile(
    r'^PL (?P<payload>\d+)'
    r'\s+'
   fr'({valid_weight_units_pattern})'
    r' '
    r'(?P<uld_count>\d+)'
    r' ULD'
)
debrief_line_re = re.compile(r'^-------- Debrief --------')
end_line_re = re.compile(r'^-------- end ---------')
tape_line_re = re.compile(r'^-------- tape --------')
main_deck_header = re.compile(r'^\s{8,}Main Deck')
pistol_metadata_re = re.compile(
    r'ver:(?P<pistol_version>[A-Z_0-9\.]+)'
    r' computer:(?P<computer>[A-Za-z0-9\-]+)'
    r' Print time:'
    r' (?P<print_time_local>\d{2}/\d{2}/\d{2} \d{4}) LCL'
    r'  (?P<print_time_gmt>\d{2}/\d{2}/\d{2} \d{4}) GMT'
)
spaces_re = re.compile(r' +')

destination_iata_or_icao_pattern = r'[A-Z]{3,4}'
destination_iata_or_icao_re = re.compile(destination_iata_or_icao_pattern)

ad_line_re = re.compile(
     r'^AD'
     r'(?P<ad_unknown1>Update|\d{4}|0\.:\d\d)' # weird unknown data.
     r'/'
     r'(?P<ad_unknown2>Update|\d{4}|0\.:\d\d|N/A|n/a)' # another weird unknown field.
     r'\.'
     r'EA0000' # constant AFAIK
     r'\.'
    fr'(?P<destination_iata_or_icao>{destination_iata_or_icao_pattern})' # (1)
     r'$')

# (1) Have observed missing destinations. Since this is required by the LIDO
#     message, let the regex blow up if it is not present.

souls_onboard_re = re.compile(r'^SOB (?P<souls_onboard>\d+)$')

# dense lines patterns are the same with different group names and one unique
# name each.

airline_and_flight_number_re = re.compile(f'(?P<airline>[A-Z]{3,6})(?P<flight_number>\d+)')

company_and_flight_number_pattern = r'[A-Z0-9_]+'

dense_line_re1 = re.compile(
     r'^'
    fr'(?P<company_and_flight_number1>{company_and_flight_number_pattern})'
     r'/'
     r'(?P<day1>[0-9]+)'
     r'\.'
     r'(?P<aircraft_registration1>[A-Z0-9]+)'
     r'\.'
     r'(?P<origin_iata_or_icao>[A-Z _]+)$'
)

dense_line_re2 = re.compile(
     r'^'
    fr'(?P<company_and_flight_number2>{company_and_flight_number_pattern})'
     r'/'
     r'(?P<day2>[0-9]+)'
     r'\.'
     r'(?P<aircraft_registration2>[A-Z0-9]+)'
     r'\.'
     r'(?P<color_code>[A-Za-z ]+)$'
)

si_line_re = re.compile(
     r'^SI ALL WGT ARE ' # preamble
    fr'(?P<all_weights_unit>{valid_weight_units_pattern})$'
)

position_line_nil_re = re.compile(r'^\-(?P<position>[A-Z0-9]+).NIL$')

position_line_re = re.compile(
     r'^\-' # starts with dash
     r'(?P<position>[A-Z0-9]+)'
     r'/'
     r'(?P<unit_load_device>.+)'
     r'/'
    fr'(?P<destination_iata_or_icao>{destination_iata_or_icao_pattern}| )' # or space
     r'/'
    fr'(?P<weight>\d+)(?P<weight_unit>{valid_weight_units_pattern})'
     r'/'
     r'(?P<building>.+)'
     r'$'
)

valid_config_name_pattern = '|'.join(VALID_CONFIG_NAME_PATTERNS)
valid_detail_weight_name_pattern = '|'.join(VALID_DETAIL_WEIGHT_NAMES)
valid_other_weight_names_pattern = '|'.join(VALID_OTHER_WEIGHT_NAMES)

# NOTE
# - this is *NOT* used by extract
# - it is used by schema
valid_weight_name_pattern = '|'.join(VALID_DETAIL_WEIGHT_NAMES + VALID_OTHER_WEIGHT_NAMES)

config_line_re = re.compile(
    # have observed negative weights in texts
    r'(?P<name>%s) +\-?(?P<value>[\d/]+$)'
    % valid_config_name_pattern
)

detail_weight_line_re = re.compile(
    r'(?P<name>%s) +(?P<weight>\d+) +(?P<forward>[\d\.]+|N/A)'
    r' +(?P<cg_percent_mac>[\d\.]+|N/A) +(?P<aft>[\d\.]+|N/A)'
    % valid_detail_weight_name_pattern
)

other_weight_line_re = re.compile(
    r'^(?P<name>%s) +(?P<weight>\d+)'
    r'($|\ +)' # either the end of the string or some spaces
    % valid_other_weight_names_pattern
)
