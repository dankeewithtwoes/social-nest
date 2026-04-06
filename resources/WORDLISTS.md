# FFUF Wordlists Guide

## Recommended SecLists Wordlists

SecLists — основной источник словарей для ffuf: https://github.com/danielmiessler/SecLists

### Directory & File Discovery

| Wordlist | Size | Use Case |
|----------|------|----------|
| `Discovery/Web-Content/common.txt` | ~4,700 | Quick initial scan |
| `Discovery/Web-Content/raft-medium-directories.txt` | ~30,000 | Standard scan |
| `Discovery/Web-Content/raft-large-directories.txt` | ~62,000 | Thorough scan |
| `Discovery/Web-Content/directory-list-2.3-medium.txt` | ~220,000 | Comprehensive scan |
| `Discovery/Web-Content/raft-medium-files.txt` | ~17,000 | File discovery |
| `Discovery/Web-Content/raft-large-files.txt` | ~37,000 | Thorough file discovery |

### API Endpoints

| Wordlist | Size | Use Case |
|----------|------|----------|
| `Discovery/Web-Content/api/api-endpoints.txt` | ~400 | Common API paths |
| `Discovery/Web-Content/api/objects.txt` | ~800 | API object names |
| `Discovery/Web-Content/swagger.txt` | ~50 | Swagger/OpenAPI endpoints |

### Subdomains

| Wordlist | Size | Use Case |
|----------|------|----------|
| `Discovery/DNS/subdomains-top1million-5000.txt` | 5,000 | Quick subdomain scan |
| `Discovery/DNS/subdomains-top1million-20000.txt` | 20,000 | Standard subdomain scan |
| `Discovery/DNS/subdomains-top1million-110000.txt` | 110,000 | Thorough subdomain scan |

### Parameters

| Wordlist | Size | Use Case |
|----------|------|----------|
| `Discovery/Web-Content/burp-parameter-names.txt` | ~6,400 | GET/POST parameter names |

### Credentials

| Wordlist | Size | Use Case |
|----------|------|----------|
| `Usernames/top-usernames-shortlist.txt` | ~17 | Quick username check |
| `Usernames/Names/names.txt` | ~10,000 | Common names |
| `Passwords/Common-Credentials/10k-most-common.txt` | 10,000 | Common passwords |
| `Passwords/Leaked-Databases/rockyou-10.txt` | 10 | Top 10 passwords |
| `Passwords/Leaked-Databases/rockyou-75.txt` | 75 | Top 75 passwords |

## Recommended File Extensions by Technology

| Technology | Extensions |
|------------|------------|
| PHP | `.php,.php3,.php4,.php5,.phtml` |
| ASP/.NET | `.asp,.aspx,.ashx,.asmx,.config` |
| Java | `.jsp,.jspx,.do,.action,.jsf` |
| Python | `.py,.wsgi` |
| Ruby | `.rb,.erb` |
| General | `.html,.htm,.txt,.xml,.json,.js,.css` |
| Backup | `.bak,.old,.orig,.swp,.save,.~,.copy` |
| Config | `.conf,.cfg,.ini,.env,.yaml,.yml,.toml` |
| Archive | `.zip,.tar,.gz,.7z,.rar` |
| Database | `.sql,.db,.sqlite,.mdb` |

## Quick Reference Patterns

```bash
# Quick scan — small wordlist, common extensions
ffuf -w common.txt -u https://target.com/FUZZ -e .php,.html,.txt -ac

# Standard scan — medium wordlist
ffuf -w raft-medium-directories.txt -u https://target.com/FUZZ -ac

# Thorough scan — large wordlist, many extensions
ffuf -w raft-large-directories.txt -u https://target.com/FUZZ -e .php,.html,.txt,.bak,.old,.conf -ac

# API discovery
ffuf -w api-endpoints.txt -u https://api.target.com/v1/FUZZ -ac

# Subdomain enumeration
ffuf -w subdomains-top1million-5000.txt -u https://FUZZ.target.com -ac
```
