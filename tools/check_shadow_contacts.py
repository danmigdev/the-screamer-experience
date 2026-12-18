"""Compatibility command for the Shadow's contacts check. See check_car_contacts.py."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_car_contacts
from check_car_contacts import affinity_mask, limit_cpu


def main():
    return check_car_contacts.main(shadow=True)


if __name__ == '__main__':
    raise SystemExit(main())
