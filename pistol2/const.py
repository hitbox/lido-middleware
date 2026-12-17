VALID_DETAIL_WEIGHT_NAMES = [
    'OEW',
    'Zero Fuel',
    'Takeoff',
    'Taxi',
    'Landing',
]


VALID_OTHER_WEIGHT_NAMES = [
    'Ramp Fuel Wt',
    'Fuel Wing Wt',
    'Fuel Center Wt',
    'Taxi Fuel Wt',
    'Takeoff Fuel',
    'PLAN FUEL BURN',
    'EST FUEL BURN',
]

VALID_CONFIG_NAME_PATTERNS = [
    r'Cargo Wt',
    r'Main Deck Wt',
    r'Belly Wt',
    r'Revenue Wt',
    r'Fwd[A-Z\d/ ]+',
    r'Aft [A-Z\d/ ]+',
    r'ACM {2,}\d',
]
