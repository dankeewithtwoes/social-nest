# FFUF Raw Request Templates

Pre-built `req.txt` шаблоны для аутентифицированного фаззинга с `ffuf --request req.txt`.

## Table of Contents
1. [JWT Bearer Token](#jwt-bearer-token)
2. [Session Cookie](#session-cookie)
3. [API Key in Header](#api-key-in-header)
4. [OAuth 2.0 Bearer](#oauth-20-bearer)
5. [Basic Auth](#basic-auth)
6. [CSRF Token + Session](#csrf-token--session)
7. [Multi-position Fuzzing](#multi-position-fuzzing)

---

## JWT Bearer Token

### GET — Directory/endpoint fuzzing
```http
GET /api/v1/FUZZ HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.YOUR_TOKEN_HERE
Accept: application/json
Connection: close
```

### POST — JSON body fuzzing
```http
POST /api/v1/users HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Authorization: Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.YOUR_TOKEN_HERE
Content-Type: application/json
Accept: application/json
Connection: close

{"action":"FUZZ","id":"1"}
```

**Usage:**
```bash
ffuf --request jwt_get.txt -w wordlist.txt -ac
ffuf --request jwt_post.txt -w wordlist.txt -ac -mc 200,201
```

---

## Session Cookie

```http
GET /admin/FUZZ HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Cookie: PHPSESSID=abc123def456; security=high
Accept: text/html,application/xhtml+xml
Connection: close
```

**Usage:**
```bash
ffuf --request session.txt -w wordlist.txt -ac
```

---

## API Key in Header

```http
GET /api/FUZZ HTTP/1.1
Host: api.target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
X-API-Key: your-api-key-here
Accept: application/json
Connection: close
```

**Usage:**
```bash
ffuf --request apikey.txt -w api-endpoints.txt -ac
```

---

## OAuth 2.0 Bearer

```http
GET /resource/FUZZ HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Authorization: Bearer ya29.your-oauth-token-here
Accept: application/json
Connection: close
```

---

## Basic Auth

```http
GET /protected/FUZZ HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Authorization: Basic YWRtaW46cGFzc3dvcmQ=
Accept: text/html
Connection: close
```

**Note:** Base64 encode `username:password` for the Authorization header.

---

## CSRF Token + Session

```http
POST /settings/FUZZ HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Cookie: session=abc123; csrftoken=xyz789
Content-Type: application/x-www-form-urlencoded
X-CSRFToken: xyz789
Connection: close

csrfmiddlewaretoken=xyz789&action=update
```

**Note:** CSRF-токены обычно обновляются — убедитесь, что токен актуален перед запуском.

---

## Multi-position Fuzzing

### IDOR — перебор ID пользователей
```http
GET /api/users/FUZZ/profile HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Authorization: Bearer YOUR_TOKEN
Accept: application/json
Connection: close
```

**Usage:**
```bash
# Generate ID range and fuzz
seq 1 10000 > ids.txt
ffuf --request idor.txt -w ids.txt -ac -mc 200
```

### Two positions — endpoint + parameter
```http
GET /api/ENDPOINT?id=ID HTTP/1.1
Host: target.com
User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36
Authorization: Bearer YOUR_TOKEN
Accept: application/json
Connection: close
```

**Usage:**
```bash
ffuf --request multi.txt -w endpoints.txt:ENDPOINT -w ids.txt:ID -mode clusterbomb -ac
```

---

## Tips

- Всегда копируйте реальный запрос из Burp Suite / DevTools — это гарантирует правильные заголовки
- Заменяйте фаззируемое значение на `FUZZ` (регистрозависимо)
- Используйте `-request-proto https` если целевой сервер работает по HTTPS
- Всегда добавляйте `-ac` для автокалибровки
- `Connection: close` помогает избежать проблем с keep-alive при массовых запросах
