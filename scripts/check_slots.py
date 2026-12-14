"""Report image slots that need attention without changing the production."""
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True

from _production import approvals, records
from _schema import Refusal, require
from _slots import inspect_slots
from approve import DecisionParser, report_error


def main():
    cli = DecisionParser(description=__doc__)
    cli.add_argument('production', type=Path)
    cli.add_argument('--json', action='store_true')
    args = cli.parse_args()
    try:
        root = args.production.resolve()
        require(root.is_dir(), 'production directory does not exist')
        report, _ = inspect_slots(root, approvals(records(root, 'approvals')))
        if args.json:
            print(json.dumps(report, indent=2))
        elif report:
            for step, issues in report.items():
                print(f'Step {step}')
                for kind, paths in issues.items():
                    for path in paths:
                        print(f'  {kind}  {path}')
        else:
            print('All approved image slots are filled.')
        return 3 if any(issues[kind] for issues in report.values()
                        for kind in ('empty', 'unselected', 'changed')) else 0
    except (Refusal, json.JSONDecodeError) as error:
        return report_error(error, 2)
    except (OSError, UnicodeError) as error:
        return report_error(error, 1)


if __name__ == '__main__':
    sys.exit(main())
