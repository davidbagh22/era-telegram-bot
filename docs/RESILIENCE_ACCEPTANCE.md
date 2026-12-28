# ERA resilience acceptance

Draft only. Do not merge or deploy until the owner explicitly approves production.

Baseline: 975c1b25cca343630995fc51695729aef7616cc1 (main and Render live), backup/era-resilience-20261227-975c1b25. Encrypted daily backup run 51914043560 verified an isolated PostgreSQL restore on 26 December. Check a fresh restore before release. Never copy live credentials or participant records into staging.

Run existing CI with synthetic fixtures first. Preserve membership, access rules, points and history. No live messages. Never replay deliveries of unknown outcome. Rollback before deployment consists of leaving main unchanged. After any separately authorised rollout, revert the merge and verify the previously accepted SHA, webhook, worker health, and queues without rewinding participant data.
