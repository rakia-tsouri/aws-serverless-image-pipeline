# Serverless Image Processing Pipeline on AWS

AWS Solutions Architect – Associate graduation project (Project 2).
**Author:** `Rakia Tsouri` · `rakia.tsouri@insat.ucar.tn` · `https://www.linkedin.com/in/rakia-tsouri-795053303/`

An event-driven image pipeline built only from managed, serverless AWS services. A user uploads a photo; the platform validates it, creates a thumbnail and a watermarked web version, extracts metadata, stores everything, notifies on completion and serves the results worldwide through CloudFront. There are no servers, no VPC and nothing running while idle.

## Table of Contents

- [Solution Overview](#solution-overview)
- [Architecture Diagram](#architecture-diagram)
- [How It Works](#how-it-works)
- [AWS Services Used](#aws-services-used)
- [Design Decisions](#design-decisions)
- [Repository Structure](#repository-structure)
- [Deployment](#deployment)
- [Testing](#testing)
- [Demo Script](#demo-script)
- [Cost](#cost)
- [Clean Up](#clean-up)
- [Well-Architected Review](#well-architected-review)
- [Limitations and Possible Extensions](#limitations-and-possible-extensions)
- [License](#license)

## Solution Overview

| Requirement | How the project meets it |
|---|---|
| Upload to an S3 source bucket | Browser uploads **directly to S3** with a pre-signed POST created by API Gateway + Lambda (no file passes through Lambda) |
| Events published to SQS | S3 `ObjectCreated` notification → SQS queue, with a dead-letter queue |
| Lambda resizes and watermarks | Pillow (Lambda layer) creates a 320 px thumbnail and a 1280 px watermarked WebP |
| Step Functions orchestrate steps | Standard workflow: validate → parallel (thumbnail · web + watermark · metadata) → save → notify, with retries and error handling |
| Results in destination bucket | `thumbs/` and `web/` prefixes in the processed bucket |
| DynamoDB metadata | Status, dimensions, format, size, dominant colour, timestamps |
| CloudFront serves images | One distribution serves the site, the processed images and the API |
| SNS notifications | Success and failure messages; CloudWatch alarms publish to the same topic |

## Architecture Diagram

![Architecture diagram](architecture/architecture.png)

The editable source is [`architecture/architecture.drawio`](architecture/architecture.drawio) (open it at [app.diagrams.net](https://app.diagrams.net); it uses the official AWS icon set). An SVG export is in [`architecture/architecture.svg`](architecture/architecture.svg).

## How It Works

The numbers match the diagram.

1. **Site and API.** The browser loads the static site from S3 through CloudFront and calls `/api/*`, which CloudFront forwards to API Gateway.
2. **Pre-signed upload.** `POST /api/uploads` runs the *presign* Lambda. It creates the DynamoDB record (`UPLOADING`, with a 24 h TTL for abandoned uploads) and returns a pre-signed S3 POST limited to JPEG/PNG/WebP and a maximum size. The browser then uploads **straight to the source bucket**.
3. **Event.** S3 sends an `ObjectCreated` event for the `uploads/` prefix to an SQS queue.
4. **Queue consumption.** The *starter* Lambda polls the queue in batches (max concurrency 5), marks the record `PROCESSING` and starts a Step Functions execution named after the image id, so a duplicate S3 event cannot start the workflow twice. Messages that fail 3 times go to the dead-letter queue and trigger a CloudWatch alarm.
5. **Workflow.** Step Functions runs *Validate* (size, content type, real image, pixel limit) and then a **Parallel** state with three Lambda tasks: thumbnail, web version with watermark, and metadata extraction. Transient errors are retried with exponential backoff; a validation error is permanent and is not retried.
6. **Results.** The resize tasks write WebP files to the processed bucket with a long cache lifetime.
7. **Status.** The workflow updates DynamoDB directly through the Step Functions SDK integration (no Lambda needed): `DONE` with metadata, or `FAILED` with the error.
8. **Notification.** The workflow publishes to SNS (optional email subscription). CloudWatch alarms for the dead-letter queue and for failed executions use the same topic.

**Delivery.** CloudFront serves `/thumbs/*` and `/web/*` from the processed bucket using Origin Access Control, so the buckets are never public. The gallery lists finished images with a DynamoDB query on a global secondary index (`status` + `createdAt`), newest first.

**Mapping to the project brief.** The brief's workflow *validate → resize → watermark → store* maps to the state machine as follows: `Validate` is the first state; `CreateWebVersion` resizes and watermarks in a single Lambda invocation (one download and one encode instead of two, which is cheaper and faster); `SaveResult` and the S3 writes are the *store* step. The thumbnail and metadata branches run beside it in the same Parallel state.
