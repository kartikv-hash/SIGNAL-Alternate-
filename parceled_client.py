"""Parceled parcel lookup with full-field discovery.

The original query only requested parcelId and state, so owner, address,
acreage, sale and assessor fields always showed "Not reported". This client
reads the API's GraphQL schema once a day, requests every simple field that
getParcel exposes (including nested objects such as a tax-assessor record),
and falls back to the known-good minimal query if discovery or the expanded
query is rejected.

Keep this file beside app.py.
"""

import json

import requests
import streamlit as st

ENDPOINT = "https://www.parceled.ai/api/"
FALLBACK_SELECTION = "parcel { parcelId state }"
_TYPE_REF = "kind name ofType { kind name ofType { kind name ofType { kind name } } }"


def _clean_key(api_key):
    return str(api_key or "").strip().strip("\\\"'")


def _parse_response(response):
    """Parse plain JSON or server-sent-event JSON."""
    try:
        return response.json()
    except ValueError:
        pass
    for line in response.text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload and payload != "[DONE]":
                try:
                    return json.loads(payload)
                except json.JSONDecodeError:
                    continue
    raise RuntimeError("Parceled returned an unreadable response.")


def _post(query, variables, api_key, timeout=25):
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "SunstripeSelect/1.0",
    }
    try:
        response = requests.post(
            ENDPOINT,
            json={"query": query, "variables": variables or {}},
            headers=headers,
            timeout=timeout,
        )
    except requests.Timeout as exc:
        raise RuntimeError("Parceled request timed out. Please try again.") from exc
    except requests.RequestException as exc:
        raise RuntimeError(f"Could not connect to Parceled: {exc}") from exc

    if response.status_code == 402:
        try:
            detail = response.json().get("message")
        except ValueError:
            detail = None
        raise RuntimeError(detail or "Parceled reports insufficient credits or a budget limit.")
    if response.status_code == 429:
        raise RuntimeError("Parceled rate limit reached. Wait briefly, then retry.")
    if response.status_code in (401, 403):
        raise RuntimeError(
            f"Parceled rejected authentication (HTTP {response.status_code}). "
            "Check that PARCELED_API_KEY in Streamlit Secrets is the active key."
        )
    if response.status_code >= 400:
        raise RuntimeError(f"Parceled request failed (HTTP {response.status_code}).")

    payload = _parse_response(response)
    if not isinstance(payload, dict):
        raise RuntimeError("Parceled returned an unexpected response format.")
    return payload


def _named_type(type_ref):
    while type_ref and type_ref.get("kind") in ("NON_NULL", "LIST"):
        type_ref = type_ref.get("ofType")
    return type_ref or {}


def _type_fields(type_name, api_key):
    """Return (field, kind, type_name) for fields that need no required arguments."""
    query = (
        "query($n: String!) { __type(name: $n) { fields { name "
        "args { type { kind } } type { " + _TYPE_REF + " } } } }"
    )
    payload = _post(query, {"n": type_name}, api_key, timeout=15)
    if payload.get("errors"):
        raise RuntimeError("Schema introspection is not available.")
    type_info = (payload.get("data") or {}).get("__type") or {}
    fields = []
    for field in type_info.get("fields") or []:
        if any((arg.get("type") or {}).get("kind") == "NON_NULL" for arg in field.get("args") or []):
            continue
        named = _named_type(field.get("type"))
        fields.append((field["name"], named.get("kind"), named.get("name")))
    return fields


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def _introspected_selection(api_key):
    """Build the getParcel selection set. Raises on failure so errors are not cached."""
    root_fields = _type_fields("Query", api_key)
    result_type = next((t for name, _, t in root_fields if name == "getParcel"), None)
    if not result_type:
        raise RuntimeError("getParcel was not found in the schema.")

    parts = []
    for name, kind, type_name in _type_fields(result_type, api_key):
        if kind in ("SCALAR", "ENUM"):
            parts.append(name)
        elif kind == "OBJECT" and type_name:
            scalars = [
                sub for sub, sub_kind, _ in _type_fields(type_name, api_key)
                if sub_kind in ("SCALAR", "ENUM")
            ]
            if scalars:
                parts.append(f"{name} {{ {' '.join(scalars[:150])} }}")

    if not any(part == "parcel" or part.startswith("parcel ") for part in parts):
        raise RuntimeError("The discovered schema has no parcel object.")
    return " ".join(parts)


def parcel_selection_set(api_key):
    try:
        return _introspected_selection(_clean_key(api_key))
    except Exception:
        return FALLBACK_SELECTION


def _query_for(selection):
    return (
        "query GetParcel($lat: Float!, $lng: Float!) { "
        "getParcel(lat: $lat, lng: $lng) { " + selection + " } }"
    )


@st.cache_data(ttl=900, show_spinner=False)
def lookup_parcel(lat, lon, api_key):
    """Look up the parcel at a point, returning the full GraphQL payload."""
    key = _clean_key(api_key)
    if not key:
        raise RuntimeError("Add PARCELED_API_KEY in Streamlit Secrets before looking up a parcel.")

    variables = {"lat": float(lat), "lng": float(lon)}
    selection = parcel_selection_set(key)
    payload = _post(_query_for(selection), variables, key)

    if payload.get("errors") and selection != FALLBACK_SELECTION:
        payload = _post(_query_for(FALLBACK_SELECTION), variables, key)
        payload["_sunstripe_note"] = (
            "The expanded field request was rejected, so only minimal parcel fields are shown."
        )

    if payload.get("errors"):
        messages = [
            str(item.get("message", "GraphQL request failed"))
            for item in payload["errors"] if isinstance(item, dict)
        ]
        raise RuntimeError("Parceled GraphQL error: " + "; ".join(messages[:3]))

    result = (payload.get("data") or {}).get("getParcel") or {}
    if not isinstance(result, dict) or not isinstance(result.get("parcel"), dict):
        payload["message"] = (
            "Parceled responded, but no parcel was found at these coordinates. "
            "Try moving the point inside the parcel boundary."
        )
    return payload
