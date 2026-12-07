import pytest

from muse_ascii import boards as B
from muse_ascii import partitions as T


def test_catalog_loads_and_s3_18_matches_hardware():
    bs = B.load_boards()
    assert len({b.id for b in bs}) == len(bs)
    b = B.board_by_id("s3-18")
    assert b.verified and b.canvas == 348 and b.mask == "circle"
    for b in bs:
        assert b.mask in ("circle", "square") and 100 < b.canvas <= min(b.screen_w, b.screen_h)


def test_board_by_status_name():
    assert B.board_by_name("Waveshare ESP32-S3-Touch-AMOLED-1.8").id == "s3-18"
    assert B.board_by_name("Nothing like it") is None


def test_partition_table_round_trip_and_ota1():
    parts = [
        T.Partition("nvs", 1, 2, 0x11000, 0xC000),
        T.Partition("ota_0", 0, 0x10, 0x20000, 0x400000),
        T.Partition("ota_1", 0, 0x11, 0x420000, 0x400000),
    ]
    blob = T.build_table(parts)
    got = T.parse_partitions(blob)
    assert got == parts
    assert T.find_ota1(got).offset == 0x420000


def test_partition_table_without_ota1():
    blob = T.build_table([T.Partition("factory", 0, 0, 0x20000, 0x300000)])
    with pytest.raises(LookupError):
        T.find_ota1(T.parse_partitions(blob))


def test_partition_garbage():
    with pytest.raises(ValueError):
        T.parse_partitions(b"\x00" * 64)
