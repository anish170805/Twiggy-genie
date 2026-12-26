"use client";

import { type FormEvent, useEffect, useState } from "react";
import { csrfHeader } from "./api";

export const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];

export const DIETS = [
  { value: "veg", label: "Vegetarian" },
  { value: "jain", label: "Jain" },
  { value: "eggetarian", label: "Eggetarian" },
  { value: "nonveg", label: "Non-veg" },
] as const;

export type Diet = (typeof DIETS)[number]["value"];

export const ALLERGENS = [
  { value: "peanut", label: "Peanut" },
  { value: "tree_nut", label: "Tree nut" },
  { value: "dairy", label: "Dairy" },
  { value: "gluten", label: "Gluten" },
  { value: "egg", label: "Egg" },
  { value: "soy", label: "Soy" },
  { value: "shellfish", label: "Shellfish" },
] as const;

type ProfileResponse = {
  id: string;
  email: string | null;
  name: string;
  city: string;
  address: string;
  diet: string;
  allergens: string[];
  default_budget: number | null;
};

type UpdatedIdentity = { id: string; email: string | null; name: string };
type ApiError = { error?: { code?: string; message?: string } };

export function ProfilePanel({
  onClose,
  onUpdated,
  onSessionExpired,
}: {
  onClose: () => void;
  onUpdated: (identity: UpdatedIdentity) => void;
  onSessionExpired: () => void;
}) {
  const [name, setName] = useState("");
  const [city, setCity] = useState("Bengaluru");
  const [address, setAddress] = useState("");
  const [diet, setDiet] = useState<Diet>("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [budget, setBudget] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");

  useEffect(() => {
    let active = true;
    fetch("/api/backend/profile", { credentials: "same-origin", cache: "no-store" })
      .then(async (response) => {
        if (!active) return;
        if (response.status === 401) {
          onSessionExpired();
          return;
        }
        if (!response.ok) {
          const data = (await response.json().catch(() => ({}))) as ApiError;
          throw new Error(data.error?.message || "We couldn’t load your profile. Please try again.");
        }
        const data = (await response.json()) as ProfileResponse;
        if (!active) return;
        setName(data.name ?? "");
        setCity(CITIES.includes(data.city) ? data.city : "Bengaluru");
        setAddress(data.address ?? "");
        setDiet((DIETS.some((item) => item.value === data.diet) ? data.diet : "veg") as Diet);
        setAllergens(Array.isArray(data.allergens) ? data.allergens : []);
        setBudget(data.default_budget != null ? String(data.default_budget) : "");
      })
      .catch((cause) => {
        if (active) setLoadError(cause instanceof Error ? cause.message : "We couldn’t load your profile. Please try again.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [onSessionExpired]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  function toggleAllergen(value: string, checked: boolean) {
    setSaved("");
    setAllergens((previous) => (checked ? [...previous, value] : previous.filter((item) => item !== value)));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || loading) return;
    setError("");
    setSaved("");
    const parsedBudget = budget.trim() === "" ? null : Number(budget);
    if (parsedBudget !== null && (!Number.isInteger(parsedBudget) || parsedBudget < 1 || parsedBudget > 100000)) {
      setError("Budget must be a whole number between 1 and 100000.");
      return;
    }
    setSaving(true);
    try {
      const headers = { "Content-Type": "application/json", ...(await csrfHeader()) };
      const response = await fetch("/api/backend/profile", {
        method: "PUT",
        credentials: "same-origin",
        headers,
        body: JSON.stringify({
          name: name.trim(),
          city,
          address: address.trim(),
          diet,
          allergens,
          default_budget: parsedBudget,
        }),
      });
      if (response.status === 401) {
        onSessionExpired();
        return;
      }
      if (!response.ok) {
        const data = (await response.json().catch(() => ({}))) as ApiError;
        throw new Error(data.error?.message || "We couldn’t save your profile. Please try again.");
      }
      const data = (await response.json()) as ProfileResponse;
      onUpdated({ id: data.id, email: data.email, name: data.name });
      setSaved("Profile saved.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "We couldn’t save your profile. Please try again.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      className="panel-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <section className="profile-panel" role="dialog" aria-modal="true" aria-labelledby="profile-heading">
        <div className="profile-head">
          <h2 id="profile-heading" className="profile-title">Profile</h2>
          <button className="panel-close" type="button" onClick={onClose} aria-label="Close profile">×</button>
        </div>
        {loading ? (
          <p className="profile-loading" role="status">Loading profile...</p>
        ) : loadError ? (
          <p className="error-message" role="alert">{loadError}</p>
        ) : (
          <form className="profile-form" onSubmit={handleSubmit}>
            <label htmlFor="profile-name">Name</label>
            <input
              id="profile-name"
              name="name"
              value={name}
              onChange={(event) => { setName(event.target.value); setSaved(""); }}
              maxLength={80}
              required
              disabled={saving}
            />
            <label htmlFor="profile-city">City</label>
            <select
              id="profile-city"
              name="city"
              value={city}
              onChange={(event) => { setCity(event.target.value); setSaved(""); }}
              disabled={saving}
              required
            >
              {CITIES.map((item) => <option key={item} value={item}>{item}</option>)}
            </select>
            <label htmlFor="profile-address">Address</label>
            <input
              id="profile-address"
              name="address"
              value={address}
              onChange={(event) => { setAddress(event.target.value); setSaved(""); }}
              maxLength={300}
              autoComplete="street-address"
              disabled={saving}
            />
            <label htmlFor="profile-diet">Diet</label>
            <select
              id="profile-diet"
              name="diet"
              value={diet}
              onChange={(event) => { setDiet(event.target.value as Diet); setSaved(""); }}
              disabled={saving}
              required
            >
              {DIETS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
            </select>
            <fieldset className="allergen-fieldset">
              <legend>Allergens</legend>
              <div className="checkbox-grid">
                {ALLERGENS.map((item) => (
                  <label className="checkbox-item" key={item.value}>
                    <input
                      type="checkbox"
                      checked={allergens.includes(item.value)}
                      onChange={(event) => toggleAllergen(item.value, event.target.checked)}
                      disabled={saving}
                    />
                    <span>{item.label}</span>
                  </label>
                ))}
              </div>
            </fieldset>
            <label htmlFor="profile-budget">Default budget (₹)</label>
            <input
              id="profile-budget"
              name="default_budget"
              type="number"
              min={1}
              max={100000}
              step={1}
              placeholder="Optional"
              value={budget}
              onChange={(event) => { setBudget(event.target.value); setSaved(""); }}
              disabled={saving}
            />
            {error && <p className="error-message" role="alert">{error}</p>}
            {saved && <p className="profile-saved" role="status">{saved}</p>}
            <div className="profile-actions">
              <button className="login-button" type="submit" disabled={saving || !name.trim()}>
                {saving ? "Saving…" : "Save profile"}
              </button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}
