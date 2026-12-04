"""Sponsorship and citizenship rule (FR11).

Detected from wording in the description. With the matching setting on, the job is
dropped; with it off, the job is kept with a tag.
"""
import re


_NO_SPONSOR = re.compile(
    r"(not|unable to|cannot|can ?not|won'?t|will not|does not|do not|doesn'?t|don'?t|are not able to|is not able to)"
    r"\s+(?:\w+\s+){0,3}?(sponsor|provide (?:visa |immigration )?sponsorship|offer (?:visa |immigration )?sponsorship)"
    r"|no (?:visa |immigration |h-?1b )?sponsorship"
    r"|without (?:the )?(?:need for |requiring )?(?:current or future |future |present or future )?"
    r"(?:visa |immigration |employer )?sponsorship"
    r"|sponsorship (?:is )?not (?:available|offered|provided)"
    r"|not eligible for (?:visa |immigration )?sponsorship", re.I)
_CITIZENS_ONLY = re.compile(
    r"(must be|be) an? (?:u\.?s\.?|united states) citizen|(?:u\.?s\.?|united states) citizenship (?:is )?required"
    r"|requires? (?:u\.?s\.?|united states) citizenship|only (?:u\.?s\.?|united states) citizens"
    r"|security clearance|(?:active|current|secret|top secret|ts/sci|public trust) clearance|\bts/sci\b"
    r"|clearance (?:is )?required|ability to obtain (?:and maintain )?(?:a )?(?:security |secret )?clearance"
    r"|\bitar\b|u\.?s\.? person", re.I)


def flags(text):
    """{"no_sponsor": bool, "citizens_only": bool} from a job description."""
    t = text or ""
    return {"no_sponsor": bool(_NO_SPONSOR.search(t)), "citizens_only": bool(_CITIZENS_ONLY.search(t))}


def apply(result, config):
    found = flags(result.job.description)
    prefs = config.sponsorship
    if found["no_sponsor"]:
        if prefs.hide_no_sponsor:
            result.drop("says it can't sponsor a visa")
            return
        result.tags.append("Says it can't sponsor")
    if found["citizens_only"]:
        if prefs.hide_citizens_only:
            result.drop("requires US citizenship or a security clearance")
            return
        result.tags.append("US citizens only")
