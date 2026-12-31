"""Use OM's guarded runner, with only Anchor policy, gains and installation checks."""
from .pipeline import Pipeline, gains
from .resources import MEASURED_SPEED_LIMIT_RAD_S, require_physical
from onboardmimic.backends.reference.runner import main

if __name__ == '__main__':
    main(Pipeline, require_physical, gains, ('anchor1',), MEASURED_SPEED_LIMIT_RAD_S)
