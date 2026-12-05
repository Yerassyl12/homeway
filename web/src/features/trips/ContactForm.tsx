import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError } from "../../api/client";
import {
  formatPhoneInput,
  isCompletePhone,
  prettyPhone,
} from "../../lib/phone";
import { t } from "../../strings";
import { getContact, putContact } from "./api";

/** Номер, на который водитель звонит кнопкой «Позвонить админу». */
export function ContactForm() {
  const queryClient = useQueryClient();
  const contact = useQuery({ queryKey: ["contact"], queryFn: getContact });
  const [value, setValue] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: putContact,
    onSuccess: (next) => {
      queryClient.setQueryData(["contact"], next);
      setValue(null);
    },
  });
  if (!contact.data) return null;
  const shown =
    value ?? (contact.data.placeholder ? "" : prettyPhone(contact.data.phone));
  return (
    <form
      className="contact-form"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate(shown);
      }}
    >
      <label className="inline-field">
        {t.runs.contact}
        <input
          type="tel"
          placeholder="+7 (___) ___-__-__"
          value={shown}
          onChange={(e) => setValue(formatPhoneInput(e.target.value, shown))}
        />
      </label>
      <button
        type="submit"
        className="btn"
        disabled={value === null || !isCompletePhone(shown) || save.isPending}
      >
        {t.common.save}
      </button>
      {contact.data.placeholder && (
        <span className="warn">{t.runs.noContact}</span>
      )}
      {save.error && (
        <span className="error" role="alert">
          {save.error instanceof ApiError ? save.error.message : t.common.error}
        </span>
      )}
    </form>
  );
}
