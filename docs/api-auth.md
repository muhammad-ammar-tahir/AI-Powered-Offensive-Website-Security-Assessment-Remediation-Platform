# Authentication API Manual Recipe

All endpoints are mounted under `/api/v1/auth`.

## 1. Sign in (bootstraps `session` and `csrf` cookies)

```bash
curl -i -X POST localhost:8000/api/v1/auth/login \
  -H 'content-type: application/json' \
  -d '{"email":"head@local","password":"devpassword","rememberDevice":false}' \
  -c cookies.txt
```

- Sets `session` (`HttpOnly`, `SameSite=Lax`, `Secure` in production)
- Sets `csrf` (readable, `SameSite=Lax`)
- Returns the authenticated `User` JSON (`id`, `email`, `name`, `role`).

## 2. Fetch current user

```bash
curl -i localhost:8000/api/v1/auth/me -b cookies.txt
```

## 3. Mutating requests (CSRF header required)

Any `POST`, `PUT`, `PATCH`, or `DELETE` under `/api/v1/*` (except `/api/v1/auth/login`) requires `X-CSRF-Token` matching the `csrf` cookie:

```bash
CSRF_TOKEN=$(awk '$6=="csrf"{print $7}' cookies.txt)

curl -i -X POST localhost:8000/api/v1/auth/refresh \
  -H "X-CSRF-Token: ${CSRF_TOKEN}" \
  -b cookies.txt \
  -c cookies.txt
```

## 4. Sign out

```bash
CSRF_TOKEN=$(awk '$6=="csrf"{print $7}' cookies.txt)

curl -i -X POST localhost:8000/api/v1/auth/logout \
  -H "X-CSRF-Token: ${CSRF_TOKEN}" \
  -b cookies.txt \
  -c cookies.txt
```

