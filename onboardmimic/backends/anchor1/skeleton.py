"""Load the bundled Anchor 1 SMPL-FK skeleton."""
from pathlib import Path

PRESET = Path(__file__).with_name('default-operator-v6.json')


def load_profile():
    from deploy.utils.teleop.pico_body import validate_pico_operator_calibration
    from deploy.utils.teleop.sparse_human import HumanToHPrimeMapper
    mapper = HumanToHPrimeMapper.from_json(str(PRESET))
    profile = validate_pico_operator_calibration(mapper.config)
    if not profile['smpl_fk']:
        raise ValueError('Invalid bundled SMPL-FK profile')
    return mapper, profile
