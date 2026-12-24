"""The municipality the app shows next to a place: its provider's, or the place's own where the
provider has places in several (model.Provider.municipality, municipalities)."""

import json

import pytest
from test_live_builds import module_providers

from schedule_pipeline import (
    aratc,
    ecoservice,
    maatc,
    pratc,
    registry,
    snapshot,
    sratc,
    svara,
    taurage,
    tratc,
)
from schedule_pipeline.build import merge_parts
from schedule_pipeline.live_builds import BUILDS
from schedule_pipeline.locations import build_locations
from schedule_pipeline.model import Area, Provider
from schedule_pipeline.registry import Registry, Settlement


def label(name):
    """The register's name of a municipality as we write it: "Šilalės rajono" -> "Šilalės r."."""
    return name.replace(" rajono", " r.") if name.endswith(" rajono") else f"{name} sav."


def registers():
    """The elderships of each municipality, from its Address Register snapshot. Not Alytaus
    RATC's six: they share one, which doesn't say whose an eldership is."""
    files = {registry.MUNICIPALITY: snapshot.REGISTRY_FILE}
    for name, value in vars(snapshot).items():
        if name.endswith("_MUNICIPALITY"):
            files[value[0]] = getattr(snapshot, name.replace("_MUNICIPALITY", "_REGISTRY_FILE"))
    return {
        label(name): {s.district for s in snapshot.load_registry(file)[0].settlements}
        for name, file in files.items()
    }


PROVIDERS = {
    provider.id: provider
    for build in BUILDS
    if build.module != svara.__name__  # Kauno r., per address: the app knows its municipality
    for provider in module_providers(build)
}
# The towns the register has in no eldership, which get one of their own.
TOWNS = {"Birštono miesto", "Druskininkų miesto", "Kupiškio miesto", "Molėtų miesto"}


def test_every_provider_says_which_municipality_its_places_are_in():
    elderships = registers()
    for provider in PROVIDERS.values():
        assert bool(provider.municipality) != bool(provider.municipalities), provider.id
        if provider.municipality:
            # The register has every eldership of the provider in that municipality.
            assert provider.elderships - TOWNS <= elderships[provider.municipality], provider.id
    # Vilniaus r. has two companies; no other municipality is named twice.
    names = [p.municipality for p in PROVIDERS.values() if p.municipality]
    names += [name for p in PROVIDERS.values() for name, _ in p.municipalities]
    assert sorted({name for name in names if names.count(name) > 1}) == ["Vilniaus r."]


def test_every_place_of_a_provider_with_several_municipalities_is_in_one():
    assert [p.id for p in PROVIDERS.values() if p.municipalities] == ["siauliai", "alytus"]
    for municipality in sratc.MUNICIPALITIES:
        places = snapshot.load_registry(municipality.registry_file)[0].settlements
        found = {sratc.PROVIDER.municipality_of(place.district) for place in places}
        assert found == {label(municipality.register[0])}
    places = aratc.town_elderships(snapshot.load_registry(snapshot.ALYTUS_REGISTRY_FILE)[0])
    found = {aratc.PROVIDER.municipality_of(place.district) for place in places.settlements}
    assert found == {label(name) for name, _ in snapshot.ALYTUS_MUNICIPALITIES}
    # Their one snapshot doesn't tell whose an eldership is: one of each.
    of = aratc.PROVIDER.municipality_of
    assert of("Krokialaukio") == "Alytaus r."
    assert of("Jiezno") == of("Šilavoto") == "Prienų r."
    assert of("Veisiejų") == "Lazdijų r."
    assert of("Merkinės") == "Varėnos r."
    assert of("Leipalingio") == "Druskininkų sav."
    assert of("Birštono miesto") == "Birštono sav."


@pytest.mark.parametrize("module", [ecoservice, maatc, pratc, taurage, tratc])
def test_job_summaries_and_failures_name_the_municipality(module):
    labels = [municipality.label for municipality in module.MUNICIPALITIES]
    assert labels == [m.provider.municipality for m in module.MUNICIPALITIES]
    assert all(labels)


def place(code, name, district):
    return Settlement(code, name, f"{name[:-2]}ų", "k.", district)


@pytest.fixture
def published():
    """Three villages of the same name, of a provider in two municipalities. Both have an
    eldership Upynos."""
    villages = Registry([place(1, "Beržai", "Upynos"), place(2, "Beržai", "Bijotų")])
    villages.settlements.append(place(3, "Beržai", "Luokės"))
    provider = Provider(
        "acme",
        "Acme",
        "https://acme.lt",
        frozenset({"Upynos", "Bijotų", "Luokės"}),
        place_lists=True,
        municipalities=(
            ("Šilalės r.", frozenset({"Upynos", "Bijotų"})),
            ("Telšių r.", frozenset({"Upynos", "Luokės"})),
        ),
    )

    def build(provider):
        rows = [
            Area("household", "Beržai", district, provider=provider.id)
            for district in ("Upynos", "Bijotų", "Luokės")
        ]
        locations, _ = build_locations(villages, rows, provider)
        part = {"generatedAt": "", "coverage": {}, "matching": {}, "files": [], "areas": []}
        return json.loads(json.dumps(merge_parts([(provider, {**part, "locations": locations})])))

    return build, provider


def test_a_place_says_its_municipality_only_when_it_is_certain(published):
    build, provider = published
    data = build(provider)
    assert {loc["district"]: loc.get("municipality") for loc in data["locations"]} == {
        "Bijotų": "Šilalės r.",
        "Luokės": "Telšių r.",
        "Upynos": None,  # in both
    }
    assert all("municipality" not in loc for loc in data["locations"] if loc["id"] == "g1")
    assert "municipality" not in data["providers"][0]


def test_a_provider_in_one_municipality_says_it_once(published):
    build, provider = published
    one = Provider(
        provider.id,
        provider.name,
        provider.url,
        provider.elderships,
        place_lists=True,
        municipality="Šilalės r.",
    )
    data = build(one)
    assert len(data["locations"]) == 3
    assert all("municipality" not in loc for loc in data["locations"])
    assert data["providers"][0]["municipality"] == "Šilalės r."
