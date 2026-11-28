#!/usr/bin/env python3

import argparse
import os
import re
import shutil
import subprocess
import sys

import yaml
from dotenv import load_dotenv

load_dotenv(os.getcwd() + '/.env')

ENV_VAR_PATTERN = re.compile(r'\$(\$|[A-Za-z_][A-Za-z0-9_]*|\{([^}]*)\})')

def interpolate_env(value):
   def split_expression(expression):
      for operator in (':-', ':?', ':+', '-', '?', '+'):
         if operator in expression:
            name, remainder = expression.split(operator, 1)
            return name, operator, remainder

      return expression, None, None

   def replace(match):
      token = match.group(1)

      if token == '$':
         return '$'

      if not token.startswith('{'):
         return os.environ.get(token, '')

      name, operator, remainder = split_expression(match.group(2))
      value = os.environ.get(name)
      is_set = value is not None
      is_non_empty = is_set and value != ''

      if operator is None:
         return value if is_set else ''

      if operator == ':-':
         return value if is_non_empty else remainder

      if operator == '-':
         return value if is_set else remainder

      if operator == ':?':
         if is_non_empty:
            return value

         raise ValueError(remainder or (name + ' is required'))

      if operator == '?':
         if is_set:
            return value

         raise ValueError(remainder or (name + ' is required'))

      if operator == ':+':
         return remainder if is_non_empty else ''

      if operator == '+':
         return remainder if is_set else ''

      return match.group(0)

   return ENV_VAR_PATTERN.sub(replace, value)


def load_services(path):
   if path is None:
      candidates = ['docker-compose.yaml', 'docker-compose.yml', 'compose.yaml', 'compose.yml']
      found = [name for name in candidates if os.path.exists(name)]
      if len(found) != 1:
         raise ValueError('Expected one Compose file in the current directory. Use --docker-compose to select a file.')
      path = found[0]

   with open(path, encoding='utf-8') as compose_file:
      compose = yaml.safe_load(compose_file)
   if not isinstance(compose, dict) or not isinstance(compose.get('services'), dict):
      raise ValueError('Expected a services mapping in the Compose file.')
   return compose['services']


def verify_service(service, global_key, private_infrastructure):
   if not isinstance(service, dict):
      raise ValueError('Expected a service definition.')
   labels = service.get('labels') or []
   if isinstance(labels, dict):
      if 'cosign.verify' not in labels:
         return None
      label_key = labels['cosign.verify']
   elif isinstance(labels, list):
      label_key = next((label.partition('=')[2] for label in labels
                        if isinstance(label, str) and label.startswith('cosign.verify=')), None)
      if label_key is None:
         return None
   else:
      raise ValueError('Expected a list or mapping of labels.')

   key = global_key or label_key
   if not isinstance(key, str) or not key or (not global_key and key == 'true'):
      raise ValueError('Specify a verification key with -k or the cosign.verify label.')
   image = service.get('image')
   image = interpolate_env(image) if isinstance(image, str) else ''
   if not image.strip():
      raise ValueError('Expected an image reference.')
   if '://' not in key and not (os.path.isfile(key) and os.access(key, os.R_OK)):
      return 3, f'Public key file missing or unreadable: {key}'

   # Compose defaults to latest when the last path component has no tag.
   if '@' not in image and ':' not in image.rsplit('/', 1)[-1]:
      image += ':latest'
   try:
      result = subprocess.run(['oras', 'resolve', '--full-reference', '--', image],
                              capture_output=True, text=True, errors='replace')
   except OSError as err:
      return 10, f'Failed to run ORAS: {err}'
   if result.returncode:
      return 10, f'Failed to resolve {image}: {result.stderr.strip()}'
   reference = result.stdout.strip()
   if not re.fullmatch(r'[^\s@]+@sha256:[0-9a-f]{64}', reference):
      return 11, f'ORAS returned an invalid SHA-256 reference for {image}: {reference!r}'

   command = ['cosign', 'verify']
   if private_infrastructure:
      command.append('--private-infrastructure')
   command.extend(['--key', key, '--', reference])
   try:
      result = subprocess.run(command)
   except OSError as err:
      return 20, f'Failed to run Cosign: {err}'
   if result.returncode:
      return 20, f'Signature verification failed for {reference}'
   return 0, f'Verified {reference}'


def main(argv):
   parser = argparse.ArgumentParser(description='Verify images selected by cosign.verify labels.')
   parser.add_argument('-k', metavar='KEY', help='verification key for all selected services')
   parser.add_argument('--docker-compose', metavar='FILE', help='Compose file to read')
   parser.add_argument('-i', '--private-infrastructure', action='store_true')
   args = parser.parse_args(argv)
   for tool, code in [('oras', 4), ('cosign', 5)]:
      if shutil.which(tool) is None:
         print(f'{tool} not found in PATH. Please install {tool}.', file=sys.stderr)
         return code

   try:
      services = load_services(args.docker_compose)
   except (OSError, ValueError, yaml.YAMLError) as err:
      print(err, file=sys.stderr)
      return 2

   first_failure = 0
   checked = False
   for name, service in services.items():
      try:
         result = verify_service(service, args.k, args.private_infrastructure)
      except ValueError as err:
         result = 2, str(err)
      if result is None:
         continue
      checked = True
      code, message = result
      print(f'{name}: {message}', file=sys.stderr if code else sys.stdout)
      first_failure = first_failure or code

   if not checked:
      print('No services selected for verification.')
   return first_failure


if __name__ == '__main__':
   sys.exit(main(sys.argv[1:]))
