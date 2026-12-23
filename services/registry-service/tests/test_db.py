"""Database tests: call the repository functions directly, without HTTP.

After an IntegrityError, PostgreSQL refuses every further statement in the same transaction,
so a test that expects one must not use conn afterwards.
"""

import pytest
from sqlalchemy.exc import IntegrityError

from db import violated_constraint
from repositories import catalogues, farms, photos, plots

UNKNOWN_ID = "00000000-0000-4000-8000-000000000000"  # a valid UUID that no row has


def plot_fields(farm_id, **changes):
    """Valid fields for one plot. Pass only what a test needs to be different."""
    fields = {
        "farm_id": farm_id,
        "name": "Block A",
        "area_m2": 1000,
        "crop_id": "tomato",
        "planting_date": "2026-03-01",
        "soil_id": "loam",
        "row_spacing_m": 1.5,
        "emitter_spacing_m": 0.4,
        "emitter_id": "dripnet-pc-1.0",
        "lat": 31.25,
        "lon": 34.79,
    }
    return {**fields, **changes}


def names(rows):
    """Sorted names: the list queries have no ORDER BY, so their order is not guaranteed."""
    return sorted(row["name"] for row in rows)


# Farms


def test_farm_round_trip(conn):
    farm = farms.create_farm(conn, name="North")

    result = farms.get_farm(conn, farm["id"])

    assert result["id"] == farm["id"]
    assert result["name"] == "North"


def test_get_unknown_farm_returns_none(conn):
    assert farms.get_farm(conn, UNKNOWN_ID) is None


def test_list_farms_is_empty_without_farms(conn):
    assert farms.list_farms(conn) == []


def test_list_farms_keeps_mixed_case_names(conn):
    farms.create_farm(conn, name="North")
    farms.create_farm(conn, name="north")

    assert names(farms.list_farms(conn)) == ["North", "north"]


def test_update_farm_name_changes_only_that_farm(conn):
    farm = farms.create_farm(conn, name="North")
    farms.create_farm(conn, name="South")

    assert farms.update_farm_name(conn, farm["id"], "West") is True

    assert farms.get_farm(conn, farm["id"])["name"] == "West"
    assert names(farms.list_farms(conn)) == ["South", "West"]


def test_update_unknown_farm_returns_false(conn):
    assert farms.update_farm_name(conn, UNKNOWN_ID, "West") is False


def test_delete_farm_removes_only_that_farm(conn):
    farm = farms.create_farm(conn, name="North")
    farms.create_farm(conn, name="South")

    assert farms.delete_farm(conn, farm["id"]) is True

    assert names(farms.list_farms(conn)) == ["South"]


def test_delete_unknown_farm_returns_false(conn):
    assert farms.delete_farm(conn, UNKNOWN_ID) is False


def test_total_plot_area_sums_only_that_farm(conn):
    north = farms.create_farm(conn, name="North")
    south = farms.create_farm(conn, name="South")
    plots.create_plot(conn, plot_fields(north["id"], name="Block A", area_m2=1000))
    plots.create_plot(conn, plot_fields(north["id"], name="Block B", area_m2=250.5))
    plots.create_plot(conn, plot_fields(south["id"], area_m2=700))

    assert farms.total_plot_area(conn, north["id"]) == 1250.5


def test_total_plot_area_is_zero_without_plots(conn):
    farm = farms.create_farm(conn, name="North")

    assert farms.total_plot_area(conn, farm["id"]) == 0


# Plots


def test_plot_round_trip(conn):
    farm = farms.create_farm(conn, name="North")
    fields = plot_fields(farm["id"])

    plot = plots.create_plot(conn, fields)
    result = plots.get_plot(conn, plot["id"])

    assert result == {"id": plot["id"], **fields}


def test_get_unknown_plot_returns_none(conn):
    assert plots.get_plot(conn, UNKNOWN_ID) is None


def test_list_plots_with_and_without_farm_filter(conn):
    north = farms.create_farm(conn, name="North")
    south = farms.create_farm(conn, name="South")
    plots.create_plot(conn, plot_fields(north["id"], name="Block A"))
    # The same name with different case is a different plot, on both databases.
    plots.create_plot(conn, plot_fields(north["id"], name="block a"))
    # The same name in another farm is allowed.
    plots.create_plot(conn, plot_fields(south["id"], name="Block A"))

    assert names(plots.list_plots(conn)) == ["Block A", "Block A", "block a"]
    assert names(plots.list_plots(conn, north["id"])) == ["Block A", "block a"]
    assert plots.list_plots(conn, UNKNOWN_ID) == []


def test_update_plot_changes_only_the_given_fields(conn):
    farm = farms.create_farm(conn, name="North")
    plot = plots.create_plot(conn, plot_fields(farm["id"]))
    other = plots.create_plot(conn, plot_fields(farm["id"], name="Block B"))
    changes = {"name": "Block C", "area_m2": 1200.5}

    assert plots.update_plot(conn, plot["id"], changes) is True

    assert plots.get_plot(conn, plot["id"]) == {**plot, **changes}
    assert plots.get_plot(conn, other["id"]) == other


def test_update_unknown_plot_returns_false(conn):
    assert plots.update_plot(conn, UNKNOWN_ID, {"name": "Block B"}) is False


def test_update_plot_rejects_a_column_that_is_not_updatable(conn):
    with pytest.raises(ValueError, match="Not updatable"):
        plots.update_plot(conn, UNKNOWN_ID, {"id": "new-id"})


def test_delete_plot_removes_only_that_plot(conn):
    farm = farms.create_farm(conn, name="North")
    plot = plots.create_plot(conn, plot_fields(farm["id"]))
    plots.create_plot(conn, plot_fields(farm["id"], name="Block B"))

    assert plots.delete_plot(conn, plot["id"]) is True

    assert names(plots.list_plots(conn)) == ["Block B"]


def test_delete_unknown_plot_returns_false(conn):
    assert plots.delete_plot(conn, UNKNOWN_ID) is False


# Photos


def test_photo_round_trip_and_replacement(conn):
    farm = farms.create_farm(conn, name="North")
    plot = plots.create_plot(conn, plot_fields(farm["id"]))

    photos.save_photo(conn, plot["id"], "first.jpg", "image/jpeg")
    assert photos.get_photo(conn, plot["id"]) == {
        "plot_id": plot["id"], "key": "first.jpg", "content_type": "image/jpeg",
    }

    photos.save_photo(conn, plot["id"], "second.png", "image/png")
    assert photos.get_photo(conn, plot["id"]) == {
        "plot_id": plot["id"], "key": "second.png", "content_type": "image/png",
    }


def test_get_photo_of_plot_without_photo_returns_none(conn):
    assert photos.get_photo(conn, UNKNOWN_ID) is None


def test_deleting_a_plot_deletes_its_photo_row(conn):
    farm = farms.create_farm(conn, name="North")
    plot = plots.create_plot(conn, plot_fields(farm["id"]))
    photos.save_photo(conn, plot["id"], "first.jpg", "image/jpeg")

    plots.delete_plot(conn, plot["id"])

    assert photos.get_photo(conn, plot["id"]) is None


# Catalogues: read-only, so these check rows that the seed inserted.


def test_crops(conn):
    tomato = {"id": "tomato", "name": "Tomato"}

    assert catalogues.get_crop(conn, "tomato") == tomato
    assert catalogues.get_crop(conn, "no-such-crop") is None
    assert len(catalogues.list_crops(conn)) == 2
    assert tomato in catalogues.list_crops(conn)


def test_soils(conn):
    loam = {"id": "loam", "name": "Loam", "available_water_mm_per_m": 175}

    assert catalogues.get_soil(conn, "loam") == loam
    assert catalogues.get_soil(conn, "no-such-soil") is None
    assert len(catalogues.list_soils(conn)) == 3
    assert loam in catalogues.list_soils(conn)


def test_emitters(conn):
    emitter = {"id": "dripnet-pc-1.6", "name": "DripNet PC", "flow_lph": 1.6}

    assert catalogues.get_emitter(conn, "dripnet-pc-1.6") == emitter
    assert catalogues.get_emitter(conn, "no-such-emitter") is None
    assert len(catalogues.list_emitters(conn)) == 4
    assert emitter in catalogues.list_emitters(conn)


# Constraints: the database itself must refuse bad data.


@pytest.mark.parametrize("column", ["farm_id", "crop_id", "soil_id", "emitter_id"])
def test_create_plot_with_unknown_reference(conn, column):
    farm = farms.create_farm(conn, name="North")
    fields = {**plot_fields(farm["id"]), column: UNKNOWN_ID}

    with pytest.raises(IntegrityError) as error:
        plots.create_plot(conn, fields)

    assert violated_constraint(error.value) == "foreign_key"


@pytest.mark.parametrize("column", list(plot_fields(UNKNOWN_ID)))
def test_create_plot_with_missing_required_field(conn, column):
    farm = farms.create_farm(conn, name="North")
    fields = {**plot_fields(farm["id"]), column: None}  # None is stored as NULL

    with pytest.raises(IntegrityError):
        plots.create_plot(conn, fields)


def test_create_farm_without_name(conn):
    with pytest.raises(IntegrityError):
        farms.create_farm(conn, name=None)


def test_create_plot_with_duplicate_name_in_the_same_farm(conn):
    farm = farms.create_farm(conn, name="North")
    plots.create_plot(conn, plot_fields(farm["id"]))

    with pytest.raises(IntegrityError) as error:
        plots.create_plot(conn, plot_fields(farm["id"]))

    assert violated_constraint(error.value) == "unique"


def test_rename_plot_to_a_name_already_in_the_farm(conn):
    farm = farms.create_farm(conn, name="North")
    plots.create_plot(conn, plot_fields(farm["id"], name="Block A"))
    plot = plots.create_plot(conn, plot_fields(farm["id"], name="Block B"))

    with pytest.raises(IntegrityError) as error:
        plots.update_plot(conn, plot["id"], {"name": "Block A"})

    assert violated_constraint(error.value) == "unique"


def test_delete_farm_that_still_has_plots(conn):
    farm = farms.create_farm(conn, name="North")
    plots.create_plot(conn, plot_fields(farm["id"]))

    with pytest.raises(IntegrityError) as error:
        farms.delete_farm(conn, farm["id"])

    assert violated_constraint(error.value) == "foreign_key"


def test_save_photo_for_unknown_plot(conn):
    with pytest.raises(IntegrityError) as error:
        photos.save_photo(conn, UNKNOWN_ID, "first.jpg", "image/jpeg")

    assert violated_constraint(error.value) == "foreign_key"
