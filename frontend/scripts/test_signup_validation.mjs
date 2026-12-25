import assert from "node:assert/strict";
import test from "node:test";

import { validateSignupCredentials } from "../lib/signup-validation.ts";

test("accepts a long matching password after policy consent", () => {
  assert.deepEqual(validateSignupCredentials("correct horse battery", "correct horse battery", true), {
    passwordLengthValid: true,
    passwordConfirmationValid: true,
    acceptedPolicies: true,
    valid: true,
  });
});

test("rejects passwords shorter than twelve characters", () => {
  assert.equal(validateSignupCredentials("shortpass1", "shortpass1", true).passwordLengthValid, false);
});

test("rejects mismatched password confirmation", () => {
  assert.equal(validateSignupCredentials("correct horse battery", "correct horse battery!", true).valid, false);
});

test("requires acceptance of both linked policies", () => {
  assert.equal(validateSignupCredentials("correct horse battery", "correct horse battery", false).valid, false);
});