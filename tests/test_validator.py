from swiss_procurement_evidence.anchors import anchors_from_sections
from swiss_procurement_evidence.schemas import Claim, Evidence, Relation
from swiss_procurement_evidence.text import numbers
from swiss_procurement_evidence.validator import check_quote, validate_claims

ANCHORS = {
    a.anchor_id: a
    for a in anchors_from_sections(
        "LH", "v1",
        [("3.1", "Sämtliche produktiven Daten müssen in der Schweiz gespeichert werden."),
         ("4.2", "Die Lösung unterstützt SAML 2.0 oder OpenID Connect. Das Budget beträgt CHF 850’000.")],
    )
}
A1, A2 = list(ANCHORS)


def claim(text, anchor, quote, status="supported", relation=Relation.supports):
    return Claim(text=text, status=status, evidence=[Evidence(anchor_id=anchor, quote=quote, relation=relation)])


def issues(claims, allowed=None):
    return validate_claims(claims, ANCHORS, list(ANCHORS) if allowed is None else allowed)


def test_exact_quote_is_accepted_despite_spacing_and_quotes():
    assert check_quote("produktiven  Daten MÜSSEN in der Schweiz", ANCHORS[A1].text)
    assert not check_quote("", ANCHORS[A1].text)
    assert not check_quote("Daten dürfen im Ausland liegen", ANCHORS[A1].text)


def test_valid_claim_has_no_issues():
    assert issues([claim("Die Datenhaltung erfolgt in der Schweiz.", A1, "in der Schweiz gespeichert werden")]) == []


def test_invented_quote_is_found():
    found = issues([claim("Hosting ist erlaubt.", A1, "Hosting im Ausland ist erlaubt")])
    assert [i.code for i in found] == ["QUOTE_NOT_FOUND", "NO_SUPPORTING_EVIDENCE"] and not found[0].blocking


def test_unknown_and_unauthorized_anchor_block():
    unknown = issues([claim("x", "gibt-es-nicht", "y")])
    assert unknown[0].code == "UNKNOWN_ANCHOR" and unknown[0].blocking
    other = issues([claim("x", A2, "SAML 2.0")], allowed=[A1])
    assert other[0].code == "UNAUTHORIZED_ANCHOR" and other[0].blocking


def test_supported_without_supporting_evidence():
    assert [i.code for i in issues([Claim(text="x", status="supported")])] == ["NO_SUPPORTING_EVIDENCE"]
    contra = claim("x", A1, "in der Schweiz gespeichert", relation=Relation.contradicts)
    assert [i.code for i in issues([contra])] == ["NO_SUPPORTING_EVIDENCE"]


def test_insufficient_claim_needs_no_evidence():
    assert issues([Claim(text="Der Applikationsstandort ist nicht ableitbar.", status="insufficient")]) == []


def test_number_in_claim_must_appear_in_quote():
    good = claim("Das Budget beträgt CHF 850'000.", A2, "Das Budget beträgt CHF 850’000.")
    assert issues([good]) == []
    bad = claim("Das Budget beträgt CHF 950'000.", A2, "Das Budget beträgt CHF 850’000.")
    found = issues([bad])
    assert found[0].code == "NUMBER_MISMATCH" and "950000" in found[0].detail


def test_numbers_normalisation():
    assert numbers("CHF 850'000 und 3,5 sowie SAML 2.0") == {"850000", "3.5", "2.0"}


def test_issue_index_points_to_the_claim():
    ok = claim("Die Datenhaltung erfolgt in der Schweiz.", A1, "in der Schweiz gespeichert werden")
    bad = claim("Das Budget beträgt CHF 1.", A2, "Das Budget beträgt CHF 850’000.")
    assert [(i.code, i.claim_index) for i in issues([ok, bad])] == [("NUMBER_MISMATCH", 1)]
