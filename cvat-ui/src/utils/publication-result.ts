// Copyright (C) CVAT.ai Corporation
//
// SPDX-License-Identifier: MIT

import type { Request } from 'cvat-core-wrapper';

export function describePublication(result: NonNullable<Request['publicationResult']>): string {
    const messages = {
        published: `Published lakeFS commit ${result.commit_id}.`,
        unchanged: 'The dataset is already up to date.',
        nothing_eligible: 'No tasks qualified for publication.',
    };
    const skipped = result.skipped_task_ids;
    return messages[result.outcome] + (skipped.length ? ` Skipped task IDs: ${skipped.join(', ')}.` : '');
}
