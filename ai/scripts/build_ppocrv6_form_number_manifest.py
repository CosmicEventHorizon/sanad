#!/usr/bin/env python3
"""Create a training manifest that upweights Form 1 record-code crops."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "dataset/prepared/ppocrv6_recognition/shared_train.txt"
OUTPUT = ROOT / "dataset/prepared/ppocrv6_recognition/shared_train_form_number_weighted.txt"
FORM_NUMBER_COPIES = 4


def main() -> None:
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    form_numbers = [line for line in lines if "__record_code.png\t" in line]
    output = lines + form_numbers * (FORM_NUMBER_COPIES - 1)
    OUTPUT.write_text("\n".join(output) + "\n", encoding="utf-8")
    print(
        f"Wrote {OUTPUT}: {len(lines)} base rows + "
        f"{len(form_numbers) * (FORM_NUMBER_COPIES - 1)} weighted record-code rows"
    )


if __name__ == "__main__":
    main()
