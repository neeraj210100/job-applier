from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.automation.fields import (
    apply_user_edits,
    build_field_plan,
    detect_key,
    group_raw_fields,
    plan_summary,
)
from app.config import Settings
from app.profile_defaults import SAMPLE_PROFILE, normalize_profile
from app.security import Vault, VaultError

PROFILE = normalize_profile(SAMPLE_PROFILE)


def raw(**kw):
    base = {
        "idx": 0, "tag": "input", "type": "text", "name": "", "id": "", "placeholder": "", "aria": "", "autocomplete": "",
        "label": "", "group_label": "", "required": False, "options": [], "selector": "", "widget": None,
        "checked": False, "value": "", "maxlength": None,
    }
    base.update(kw)
    return base


# ---------------------------------------------------------------------------
# Vault
# ---------------------------------------------------------------------------


def test_vault_generates_key_and_roundtrips(tmp_path):
    s = Settings(data_dir=tmp_path / "data")
    v = Vault(s)
    assert s.vault_key_path.exists()
    token = v.encrypt({"app_id": "abc", "app_key": "secret"})
    assert "secret" not in token
    assert Vault(s).decrypt(token) == {"app_id": "abc", "app_key": "secret"}
    assert v.decrypt(None) == {}


def test_vault_env_key_and_bad_key(tmp_path):
    key = Fernet.generate_key().decode()
    s = Settings(data_dir=tmp_path / "data", vault_key=key)
    v = Vault(s)
    tok = v.encrypt({"x": "y"})
    assert Vault(Settings(data_dir=tmp_path / "data2", vault_key=key)).decrypt(tok) == {"x": "y"}
    with pytest.raises(VaultError):
        Vault(Settings(data_dir=tmp_path / "data3", vault_key="not-a-key"))


def test_vault_cannot_decrypt_with_other_key(tmp_path):
    v1 = Vault(Settings(data_dir=tmp_path / "a"))
    tok = v1.encrypt({"secret": "value"})
    v2 = Vault(Settings(data_dir=tmp_path / "b"))
    with pytest.raises(VaultError):
        v2.decrypt(tok)


# ---------------------------------------------------------------------------
# Field classification / mapping
# ---------------------------------------------------------------------------


def test_demo_like_form_is_fully_prefilled():
    fields = [
        raw(idx=0, id="first_name", name="first_name", label="First name *", required=True, selector="#first_name"),
        raw(idx=1, id="last_name", name="last_name", label="Last name *", required=True, selector="#last_name"),
        raw(idx=2, id="email", name="email", type="email", label="Email *", required=True, selector="#email"),
        raw(idx=3, id="phone", name="phone", type="tel", label="Phone *", required=True, selector="#phone"),
        raw(idx=4, id="country", name="country", tag="select", type="select-one", label="Country *", required=True,
            selector="#country", options=[{"value": "", "label": "Select…"}, {"value": "India", "label": "India"}, {"value": "Other", "label": "Other"}]),
        raw(idx=5, id="city", name="city", label="Current city", selector="#city"),
        raw(idx=6, id="linkedin_url", name="linkedin_url", type="url", label="LinkedIn profile", selector="#linkedin_url"),
        raw(idx=7, id="resume", name="resume", type="file", label="Resume / CV * (PDF, DOCX or TXT)", required=True, selector="#resume"),
        raw(idx=8, id="cover_letter", name="cover_letter", tag="textarea", type="textarea", label="Cover letter", selector="#cover_letter"),
        raw(idx=9, id="work_authorization", name="work_authorization", tag="select", type="select-one",
            label="Are you legally authorized to work in this country? *", required=True, selector="#work_authorization",
            options=[{"value": "", "label": "Select…"}, {"value": "Yes", "label": "Yes"}, {"value": "No", "label": "No"}]),
        raw(idx=10, id="notice_period", name="notice_period", tag="select", type="select-one", label="Notice period *", required=True,
            selector="#notice_period", options=[{"value": "", "label": "Select…"}, {"value": "30 days", "label": "30 days"}, {"value": "60 days", "label": "60 days"}]),
        raw(idx=11, id="visa_yes", name="visa_sponsorship", type="radio", value="Yes", label="Yes", group_label="Will you require sponsorship for employment visa status? *", required=True, selector="#visa_yes"),
        raw(idx=12, id="visa_no", name="visa_sponsorship", type="radio", value="No", label="No", group_label="Will you require sponsorship for employment visa status? *", required=True, selector="#visa_no"),
        raw(idx=13, id="why", name="why_interested", tag="textarea", type="textarea", label="Why are you interested in this role? (optional)", selector="#why"),
        raw(idx=14, id="consent", name="consent", type="checkbox", label="I agree to the privacy policy. *", required=True, selector="#consent"),
    ]
    plan = build_field_plan(fields, PROFILE, {}, "", cover_letter="Dear hiring team, ...")
    by_key = {}
    for f in plan:
        by_key.setdefault(f["key"], []).append(f)
    assert by_key["first_name"][0]["value"] == "Aarav"
    assert by_key["email"][0]["value"] == "aarav.sharma@example.com"
    assert by_key["country"][0]["value"] == "India"
    assert by_key["location"][0]["value"] == "Bengaluru"  # city-specific label
    assert by_key["resume_file"][0]["value"] == "resume"
    assert by_key["cover_letter_text"][0]["source"] == "cover_letter.generated"
    assert by_key["work_authorization"][0]["value"] == "Yes"
    assert by_key["notice_period"][0]["value"] == "30 days"
    visa = by_key["visa_sponsorship"][0]
    assert visa["type"] == "choice" and visa["display_value"] == "No"
    assert by_key["consent"][0]["value"] is True
    why = [f for f in plan if f["label"].startswith("Why are you interested")][0]
    assert why["source"] == "custom_answer"
    assert why["value"].startswith("I am drawn to roles")
    summary = plan_summary(plan)
    assert summary["missing_required"] == 0 and summary["filled"] == len(plan)


def test_ambiguous_text_should_not_match_companies():
    # "Are you subject to restrictions with your current employer?" is a yes/no question.
    f = next(g for g in group_raw_fields([raw(idx=0, type="combobox", id="question_1", widget="react-select",
                                               label="Are you subject to any employment agreements with your current employer or a past employer? *", required=True)])
             if g.uid == "f0")
    assert detect_key(f) == "custom"


def test_eeo_defaults_choose_decline_variants():
    # Lever-native race radio: nesting forces inner labels; verify decline option is picked, not option 0.
    race_options = ["Hispanic or Latino", "White (Not Hispanic or Latino)", "Decline to self-identify"]
    raws = []
    for i, label in enumerate(race_options):
        raws.append(raw(idx=i, name="eeo[race]", type="radio", label=label, group_label="Race", selector=f"#race{i}"))
    plan = build_field_plan(raws, PROFILE, {})
    race = plan[0]
    assert race["key"] == "race" and race["label"] == "Race / Ethnicity"
    assert race["value"] == "opt2" and race["display_value"] == "Decline to self-identify"
    assert race["source"] == "eeo_default"

    # Lever veteran select variant
    vet = group_raw_fields([raw(idx=0, tag="select", type="select-one", name="eeo[veteran]", label="Veteran status",
                                options=[{"value": "", "label": "Select ..."},
                                         {"value": "I am a Protected Veteran", "label": "I identify as one or more of the classifications of protected veteran listed above"},
                                         {"value": "I am not a Protected Veteran", "label": "I am not a protected veteran"},
                                         {"value": "Decline to self-identify", "label": "I decline to self-identify for protected veteran status"}])])[0]
    plan = build_field_plan([raw(idx=0, tag="select", type="select-one", name="eeo[veteran]", label="Veteran status",
                                 options=vet.options)], PROFILE, {})
    assert plan[0]["value"] == "Decline to self-identify"

    # Disability wording "I do not want to answer"
    disc = group_raw_fields([raw(idx=0, tag="select", type="select-one", id="disabilitySelectElement", name="eeo[disability]",
                                 label="Disability status", options=[{"value": "", "label": "Select ..."},
                                                                     {"value": "Yes", "label": "Yes, I have a disability"},
                                                                     {"value": "No", "label": "No, I do not have a disability"},
                                                                     {"value": "decline", "label": "I do not want to answer"}])])[0]
    plan = build_field_plan([raw(idx=0, tag="select", type="select-one", id="disabilitySelectElement", name="eeo[disability]", label="Disability status",
                                 options=disc.options)], PROFILE, {})
    assert plan[0]["display_value"] == "I do not want to answer"


def test_eeo_combobox_gets_fallback_texts():
    plan = build_field_plan([raw(idx=0, type="combobox", id="veteran_status", widget="react-select", label="Veteran Status", selector="#veteran_status")], PROFILE, {})
    f = plan[0]
    assert f["key"] == "veteran"
    assert "I don't wish to answer" in f["alternatives"]
    assert f["value"] == "Decline to self-identify"


def test_optional_eeo_survey_without_decline_is_skipped():
    raws = [raw(idx=i, name="surveysResponses[x][responses][field1]", type="radio", label=l, group_label=l, selector=f"#s{i}")
            for i, l in enumerate(["Female", "Male", "Non-binary"])]
    plan = build_field_plan(raws, PROFILE, {})
    assert plan == []


def test_foreign_work_authorization_question_needs_input():
    # Lever custom card: "Are you eligible to work in the United States?" must not be auto-answered from an India profile.
    raws = [raw(idx=i, name="cards[uuid][field0]", type="checkbox", label=l, group_label="WORK ELIGIBILITY Are you eligible to work in the United States?", selector=f"#c{i}")
            for i, l in enumerate(["Yes", "No"])]
    plan = build_field_plan(raws, PROFILE, {})
    f = plan[0]
    assert f["required"] is True  # cards are custom-required on Lever
    assert f["key"] == "custom" and f["needs_input"] is True and f["value"] == ""

    # Same question for the candidate's own country maps to Yes.
    raws_in = [raw(idx=i, name="cards[uuid][field0]", type="checkbox", label=l, group_label="Are you legally authorized to work in India?", selector=f"#i{i}")
               for i, l in enumerate(["Yes", "No"])]
    f = build_field_plan(raws_in, PROFILE, {})[0]
    assert f["key"] == "work_authorization" and f["display_value"] == "Yes" and not f["needs_input"]


def test_custom_answer_near_miss_is_not_reused():
    fields = [raw(idx=0, type="combobox", id="q_dutch", widget="react-select", label="Are you fluent in Dutch? *", required=True, selector="#q_dutch")]
    plan = build_field_plan(fields, PROFILE, {})
    assert plan[0]["needs_input"] is True and plan[0]["value"] == ""  # must not reuse "fluent in English -> Yes"
    fields[0]["label"] = "Are you fluent in English? *"
    fields[0]["id"] = "q_english"
    plan = build_field_plan(fields, PROFILE, {})
    assert plan[0]["source"] == "custom_answer" and plan[0]["value"] == "Yes"


def test_unknown_required_field_is_flagged_and_editable():
    fields = [
        raw(idx=0, id="q1", name="q1", type="combobox", widget="react-select", label="Do you have experience selling to enterprise customers? *", required=True, selector="#q1"),
        raw(idx=1, id="greeting", name="greeting", label="How did you hear about us?", selector="#greeting"),
    ]
    plan = build_field_plan(fields, PROFILE, {})
    assert plan[0]["needs_input"] is True and plan[0]["required"] is True
    assert plan_summary(plan)["missing_required"] == 1
    assert plan[1]["key"] == "how_did_you_hear" and plan[1]["value"] == "Company careers page"

    plan = apply_user_edits(plan, [{"uid": plan[0]["uid"], "value": "Yes"}])
    assert plan[0]["value"] == "Yes" and plan[0]["needs_input"] is False and plan[0]["source"] == "user_edit"
    assert plan_summary(plan)["missing_required"] == 0


def test_apply_user_edits_validates_options_and_checkbox():
    raws = [raw(idx=i, name="visa_sponsorship", type="radio", label=l, group_label="Will you require sponsorship?", selector=f"#v{i}")
            for i, l in enumerate(["Yes", "No"])]
    plan = build_field_plan(raws, PROFILE, {})
    uid = plan[0]["uid"]
    opt_no = next(o for o in plan[0]["options"] if o["label"] == "No")
    opt_yes = next(o for o in plan[0]["options"] if o["label"] == "Yes")
    assert plan[0]["value"] == opt_no["value"]
    plan = apply_user_edits(plan, [{"uid": uid, "value": opt_yes["value"]}])
    assert plan[0]["display_value"] == "Yes" and plan[0]["source"] == "user_edit"
    plan = apply_user_edits(plan, [{"uid": uid, "value": "not-a-real-option"}])
    assert plan[0]["display_value"] == "Yes"  # invalid edits ignored
    consent = build_field_plan([raw(idx=0, id="consent", name="consent", type="checkbox", label="I agree to the terms *", required=True, selector="#consent")], PROFILE, {})
    assert consent[0]["value"] is True
    consent = apply_user_edits(consent, [{"uid": consent[0]["uid"], "value": False}])
    assert consent[0]["value"] is False and consent[0]["needs_input"] is True


def test_pronouns_are_never_guessed():
    raws = [raw(idx=i, name="pronouns", type="checkbox", label=l, group_label="Pronouns", selector=f"#p{i}") for i, l in enumerate(["He/him", "She/her", "They/them"])]
    assert build_field_plan(raws, PROFILE, {}) == []  # optional => skipped entirely


def test_group_label_not_just_option_text():
    # A group of checkboxes inside a container labeled "Yes"/"No" must get the question text from group_label.
    from app.automation.fields import group_raw_fields

    raws = [raw(idx=0, name="cards[a][field0]", type="checkbox", label="Yes", group_label="Are you eligible to work in the United States?", selector="#y"),
            raw(idx=1, name="cards[a][field0]", type="checkbox", label="No", group_label="Are you eligible to work in the United States?", selector="#n")]
    g = group_raw_fields(raws)[0]
    assert g.required is True
    assert g.label == "Are you eligible to work in the United States?"
    assert [o["label"] for o in g.options] == ["Yes", "No"]
