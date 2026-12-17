# Tasks

## 1. Setup stack

- [ ] 1.1 Add the `SignInDays` parameter, the `SetSignInDuration` condition, the function role (only `iam:UpdateLoginProfile` on the user), the inline function, the custom resource (`ServiceTimeout` 300) and the `SignInDuration` output to `icedepot-setup.yaml`; verify with cfn-lint and `tests/unit/setup_stack/test_template.py`
- [ ] 1.2 Test the inline function from the template against a fake IAM endpoint and a fake CloudFormation response URL: request body on the wire, retries, delete clears, failure still answers success with "Not set", in `tests/unit/setup_stack/test_sign_in_function.py`
- [ ] 1.3 Keep the moto deploy test working with `SignInDays` 0 (moto runs no custom resource function without Docker)

## 2. App

- [ ] 2.1 Keep the sign-in session on `Connection` (hidden), add `core/sign_in.py` to read and describe the duration, and add it to `status.Overview`; verify in `tests/unit/core/test_sign_in.py` and `test_status.py`
- [ ] 2.2 Show the duration and the advice in `icedepot status` and on the home page; verify in the CLI and home page tests

## 3. Setup steps and docs

- [ ] 3.1 Remove the root console step, name `SignInDays` with its explanation in the form step (`setup_guide.py`); verify on the setup page and in `icedepot setup aws`
- [ ] 3.2 Update `README.md`, `docs/aws-access.md` (console steps as the fallback) and `docs/SPEC.md` (9, 10.1)
- [ ] 3.3 Run `uv run poe check` and `openspec validate --all --strict` and verify both pass
