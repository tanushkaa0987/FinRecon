"""Generate the reproducible FinRecon CSV files."""

from pathlib import Path

from finrecon.synthetic_data import (
    DEFAULT_SEED,
    generate_synthetic_datasets,
    save_synthetic_datasets,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIRECTORY = PROJECT_ROOT / "data" / "synthetic"


def main() -> None:
    datasets = generate_synthetic_datasets(seed=DEFAULT_SEED)
    saved_paths = save_synthetic_datasets(datasets, OUTPUT_DIRECTORY)
    print(f"Generated {len(datasets['transactions']):,} synthetic transactions.")
    print(f"Random seed: {DEFAULT_SEED}")
    for path in saved_paths:
        print(f"{path.relative_to(PROJECT_ROOT)}: {path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
