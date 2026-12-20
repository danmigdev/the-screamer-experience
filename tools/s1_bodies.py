"""Stage each guarded S1 body before building its cockpit and HD paint table."""

from pathlib import Path
import tempfile

import car_body
import car_contacts
import repair_bullet
import repair_hammer
import repair_panther
import repair_rising_sun
import repair_tiger
import repair_yankee
from repair_shadow import HEADER, PART


ADAPTERS = (repair_tiger, repair_hammer, repair_rising_sun, repair_panther, repair_yankee, repair_bullet)


def rebuild(source, extract, track):
    """Replace the export once, after all visible and collision ranges agree."""
    source = Path(source)
    with source.open('rb') as stream:
        header = stream.read(60)
        if len(header) != 60 or header[:4] != b'SCRM':
            raise ValueError('Missing driving export')
        count = HEADER.unpack_from(header)[4]
        if not 0 < count <= 100000:
            raise ValueError('Invalid car part count')
        table = stream.read(count * PART.size)
        if len(table) != count * PART.size:
            raise ValueError('Truncated car part table')
        parts = list(PART.iter_unpack(table))
    with tempfile.TemporaryDirectory(dir=source.parent) as tmp:
        current = source
        owners = []
        for i, adapter in enumerate(ADAPTERS):
            # Some models need their own pane triangulation or single-entry check.
            if hasattr(adapter, 'reference'):
                pivots, windows = adapter.reference(extract, track)
            else:
                pivots, windows = car_body.reference(extract, track, adapter.MEMBER)
            target = car_body.identify(parts, adapter.MEMBER, pivots)
            owners.append(parts[target][4])
            out = Path(tmp) / f'body{i}.scrm'
            if not adapter.repair(current, out, pivots=pivots, windows=windows):
                raise ValueError('Expected an unmodified exported car')
            if current != source:
                current.unlink()
            current = out
        if not car_contacts.preserve_contacts(source, current, current, owners):
            raise ValueError('Expected fresh car contact ranges')
        current.replace(source)
