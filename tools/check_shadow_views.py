"""Compatibility command for the Shadow's views check. See check_car_views.py."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_car_views
from check_car_views import coverage, groups_for_pose, holes


def main():
    return check_car_views.main(shadow=True)


if __name__ == '__main__':
    raise SystemExit(main())
