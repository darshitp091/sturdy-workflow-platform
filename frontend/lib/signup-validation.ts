export const SIGNUP_PASSWORD_MIN_LENGTH = 12;

export function validateSignupCredentials(
  password: string,
  confirmation: string,
  acceptedPolicies: boolean,
) {
  const passwordLengthValid = [...password].length >= SIGNUP_PASSWORD_MIN_LENGTH;
  const passwordConfirmationValid = password === confirmation;
  return {
    passwordLengthValid,
    passwordConfirmationValid,
    acceptedPolicies,
    valid: passwordLengthValid && passwordConfirmationValid && acceptedPolicies,
  };
}