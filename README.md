# cosign-docker-verify
Helper script to verify Docker images using cosign and docker-compose

# Dependencies
 - Python >=3.7
 - python3-yaml
 - python3-dotenv
 - cosign
 - oras with support for `resolve --full-reference`

# Installation on apt based sytems

```
apt install git python3-yaml python3-dotenv oras
git clone https://github.com/Hank-IT/cosign-docker-verify.git /opt/cosign-docker-verify
```

# Docker-compose api
The script reads labels of docker-compose service definitions, if you wish to enable verification for a service add the following label:
```
cosign.verify=true
```

The script also allows you to directly specify a verification key:
```
cosign.verify=hashivault://<key-name>
```

The script also expands environment variables used in the "image" property of the service definition. System variables and .env variables are used.

# Usage

## docker-compose
The script tries to find the docker-compose file in the current directory by the following names: `docker-compose.yml` `docker-compose.yaml`.
If your docker-compose file is named differently you have to specify the name using:
```
./verify.py --docker-compose=<path>
```

## With global key for all services:
```
./verify.py -k <key>
```

## With per service key from docker-compose:
```
./verify.py
```

## Ignore cosign transparency log:
```
./verify.py --private-infrastructure
```

## Verification and exit codes

For each service selected by a `cosign.verify` label, the script resolves its image with `oras resolve --full-reference` and passes the resulting `repository@sha256:…` reference to `cosign verify`. Install both CLIs on the machine running the script and make them available in `PATH`.

| Code | Meaning |
| ---: | --- |
| 0 | All selected services passed verification. Help and a run with no selected services also exit successfully. |
| 2 | Invalid arguments or Compose configuration, including an unreadable or ambiguous Compose file, missing required image variable, or missing key specification. |
| 3 | The specified local public key file is missing or unreadable. Cosign key URIs such as `hashivault://…` are passed directly to Cosign. |
| 4 | ORAS is missing from `PATH`. |
| 5 | Cosign is missing from `PATH`. |
| 10 | ORAS failed to resolve the image reference. |
| 11 | ORAS succeeded but returned an invalid full reference or SHA-256 digest. |
| 20 | Cosign failed to verify the resolved reference. |

The script reports each selected service and continues after a service failure. If several services fail, the process exits with the code from the first failure in Compose file order.
