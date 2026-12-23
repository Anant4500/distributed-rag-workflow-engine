import { TextField } from '../../components/ui'

/** The same rules wherever somebody chooses a password. The server checks them as well. */
export function NewPasswordField({ label, name }: { label: string; name: string }) {
  return (
    <TextField
      label={label}
      name={name}
      type="password"
      autoComplete="new-password"
      minLength={12}
      maxLength={128}
      hint="At least 12 characters. A few random words work well."
      required
    />
  )
}
