import re

import boto3


class IamHelper:
    """Look up the IAM roles the workshop's CloudFormation stacks create.

    CloudFormation names a role `<stack>-<LogicalId>-<random>`, so the lookup
    prefers that shape over a bare substring match. A bare match (for example a
    pre-existing role literally named `BatchJobRole` in a shared account) would
    otherwise be picked first and the job would run with the wrong permissions.
    """

    def __init__(self):
        self.iam_client = boto3.client('iam')

    def _candidates(self, pattern):
        paginator = self.iam_client.get_paginator('list_roles')
        matches = []
        for page in paginator.paginate():
            for role in page['Roles']:
                if pattern.lower() in role['RoleName'].lower():
                    matches.append(role)
        return matches

    def _pick(self, pattern, roles):
        if not roles:
            return None
        cfn_shape = re.compile(rf'^.+-{re.escape(pattern)}-[A-Za-z0-9]+$', re.IGNORECASE)
        stack_roles = [r for r in roles if cfn_shape.match(r['RoleName'])]
        pool = stack_roles or roles
        # Newest first: when a stack was re-created, the latest role is the live one.
        pool.sort(key=lambda r: r['CreateDate'], reverse=True)
        if len(pool) > 1:
            print(f"IamHelper: {len(pool)} roles match '{pattern}', using {pool[0]['RoleName']}")
        return pool[0]

    def find_role_by_pattern(self, pattern):
        try:
            role = self._pick(pattern, self._candidates(pattern))
            return role['RoleName'] if role else None
        except Exception as e:
            print(f"Error: {e}")
            return None

    def find_role_arn_by_pattern(self, pattern):
        try:
            role = self._pick(pattern, self._candidates(pattern))
            return role['Arn'] if role else None
        except Exception as e:
            print(f"Error: {e}")
            return None
