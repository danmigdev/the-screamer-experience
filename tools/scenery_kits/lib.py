"""Material library of the kits: one registry of named materials (kit prefix / name), defined by
the kit modules at import, resolved when a Dressing is written."""

from . import painter as P

MATERIALS = {}


def define(name, painter, **kw):
    """Registers (or returns the existing) material; returns its name."""
    if name not in MATERIALS:
        MATERIALS[name] = P.Material(name, painter, **kw)
    return name


def get(name):
    return MATERIALS[name]


# Shared materials used by several kits ------------------------------------------------------

def shared():
    d = define
    return {
        "plaster": d("com/plaster", P.p_plaster, size=(128, 128), cls=P.FACADE),
        "plaster_rough": d("com/plaster_rough", P.p_plaster, size=(128, 128), cls=P.FACADE, rough=1.0, patches=0.6,
                           cracks=0.5, stains=0.8),
        "whitewash": d("com/whitewash", P.p_plaster, size=(128, 128), cls=P.FACADE, base="#f6f4ee", patches=0.2,
                       stains=0.3, cracks=0.1),
        "wood": d("com/wood", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a6a4a"),
        "wood_dark": d("com/wood_dark", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#4a3a2c", boards=6),
        "wood_grey": d("com/wood_grey", P.p_planks, size=(128, 128), cls=P.WOOD, colour="#8a8478", weather=0.8),
        "metal": d("com/metal", P.p_metal, size=(64, 64), cls=P.METAL),
        "metal_dark": d("com/metal_dark", P.p_metal, size=(64, 64), cls=P.METAL, colour="#4a4c50", rust=0.1),
        "concrete": d("com/concrete", P.p_plaster, size=(128, 128), cls=P.CONCRETE, base="#b0aca4", rough=1.0,
                      patches=0.4, stains=0.9, cracks=0.4),
        "glass": d("com/glass", P.p_flat, size=(16, 16), cls=P.FACADE, colour="#3a4652", tint=False),
        "dark": d("com/dark", P.p_flat, size=(16, 16), cls=P.OTHER, colour="#1c1a18", tint=False),
        "corrugated": d("com/corrugated", P.p_corrugated, size=(128, 128), cls=P.METAL),
        "corrugated_rust": d("com/corrugated_rust", P.p_corrugated, size=(128, 128), cls=P.METAL, rust=0.8),
        "bark": d("com/bark", P.p_bark, size=(64, 128), cls=P.WOOD, style="furrowed"),
    }
