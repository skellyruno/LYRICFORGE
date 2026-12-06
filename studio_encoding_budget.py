"""Resolution-aware hardware encoding budgets, preserving existing HD settings."""


def hardware_bitrate(speed, width, height):
    megapixels = width * height / 1_000_000
    # Preserve the existing rate policy through 1080p. The former fixed
    # 12 Mbps ceiling starved UHD footage of the expected spatial bit budget.
    ceiling = max(12., min(48., 12. * (width * height) / (1920 * 1080)))
    factor = 4. if speed == 'fast' else 5.5 if speed == 'balanced' else 7.
    return round(max(1.5, min(ceiling, megapixels * factor)), 1)
