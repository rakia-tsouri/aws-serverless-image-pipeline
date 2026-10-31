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

## AWS Services Used

| Service | Role in this project | Exam concept it demonstrates |
|---|---|---|
| **S3** (source, processed, frontend) | Storage, event source, static hosting | Bucket policies (HTTPS-only on all buckets, CloudFront-only read on processed and frontend), lifecycle rules, storage classes, event notifications, default encryption, CORS |
| **SQS + DLQ** | Buffer between uploads and processing | Decoupling, retries, visibility timeout, redrive policy |
| **Lambda** (6 functions) + **Layer** | Presign, API reads, queue consumer, validate, process, metadata | Event-driven compute, least-privilege execution roles, layers for large dependencies |
| **Step Functions** (Standard) | Orchestration | Parallel state, Retry/Catch, direct SDK integrations, idempotent execution names |
| **API Gateway** (HTTP API) | Upload-link and read endpoints | Managed API front door, throttling |
| **DynamoDB** | Image records | On-demand capacity, GSI design, TTL |
| **CloudFront** | One global entry point for site, images and API | Multiple origins and behaviours, Origin Access Control, cache policies |
| **SNS** | Notifications | Pub/sub fan-out |
| **CloudWatch + X-Ray** | Alarms and tracing | Monitoring, alerting, distributed tracing |
| **CloudFormation (SAM)** | Everything is code | Infrastructure as code, repeatable deployments |

## Design Decisions

**Why SQS between S3 and the workflow?** S3 can start Lambda directly, but SQS absorbs traffic bursts, lets the consumer's concurrency be capped, retries failures independently of the uploader and keeps failed messages in a dead-letter queue for inspection.

**Why Step Functions instead of one big Lambda?** Each step stays small and independently retryable, the thumbnail, web version and metadata run in parallel, the execution history shows exactly where a job failed, and error handling is declared instead of coded.

**Why a pre-signed POST?** Uploads go directly to S3, so Lambda and API Gateway never carry the file and there is no 10 MB payload limit to work around. The POST policy enforces content type and size at the S3 edge.

**Why an HTTP API?** It is cheaper and simpler than a REST API for this use case. The trade-off is that features such as WAF association and response caching are not available; see extensions.

**Why put the API behind CloudFront?** The browser talks to a single origin, so there is no CORS configuration for the API and the site, images and API share one domain.

**Why does the starter name the execution after the image id?** S3 delivers events at least once. A fixed name makes a duplicate event harmless.

**Why x86_64 and Python 3.12?** The Pillow layer is built for `manylinux x86_64` by `scripts/build_layer.sh`, which works from any operating system.

## Repository Structure

```
.
├── README.md
├── template.yaml                    # SAM / CloudFormation: the whole stack
├── architecture/                    # diagram (png, svg, editable drawio)
├── source/
│   ├── functions/
│   │   ├── presign/                 # POST /api/uploads
│   │   ├── images/                  # GET /api/images, GET /api/images/{id}
│   │   ├── starter/                 # SQS -> Step Functions
│   │   ├── validate/                # workflow step 1
│   │   ├── process/                 # thumbnail + web/watermark
│   │   └── metadata/                # dimensions, format, dominant colour
│   ├── layers/pillow/               # requirements.txt (layer is built by script)
│   ├── statemachine/                # Amazon States Language definition
│   └── frontend/index.html          # upload + gallery UI
├── scripts/
│   ├── build_layer.sh
│   ├── deploy.sh
│   ├── destroy.sh
│   └── smoke_test.py                # end-to-end test against the deployed stack
└── tests/test_functions.py          # unit tests (moto)
```

## Deployment

### Prerequisites

- An AWS account and the [AWS CLI](https://aws.amazon.com/cli/) configured (`aws configure`)
- [AWS SAM CLI](https://docs.aws.amazon.com/serverless-application-model/latest/developerguide/install-sam-cli.html)
- Python 3.12+ with `pip` (only used to download the Pillow layer)
- A bash shell (macOS, Linux, WSL or Git Bash on Windows)

### One command

```bash
git clone https://github.com/<rakia-tsouri>/aws-serverless-image-pipeline.git
cd aws-serverless-image-pipeline

# optional: pass an email address to receive job notifications
STACK_NAME=image-pipeline AWS_REGION=us-east-1 ./scripts/deploy.sh you@example.com
```

The stack name must be lowercase letters, digits and hyphens because it is part of the bucket names. The first deployment takes about 5 minutes (CloudFront is the slow part). At the end the script prints the site URL.

If you passed an email address, confirm the SNS subscription email to receive notifications.

### What the script does

1. `scripts/build_layer.sh` downloads Pillow for Lambda (Linux x86_64) into `source/layers/pillow/python`.
2. `sam deploy` packages the functions and deploys `template.yaml`.
3. `aws s3 sync` uploads `source/frontend` to the frontend bucket.
4. `aws cloudfront create-invalidation` refreshes the cached site.

## Testing

**Unit tests** (no AWS account needed; S3 and DynamoDB are mocked):

```bash
pip install pytest "moto[s3,dynamodb]" boto3 pillow
pytest
```

**End-to-end test** against the deployed stack:

```bash
python scripts/smoke_test.py https://<your-distribution>.cloudfront.net          # expects DONE
python scripts/smoke_test.py https://<your-distribution>.cloudfront.net --bad    # corrupt file, expects FAILED
```

**Manual checks worth showing in a review**

- Step Functions console → open an execution to see the parallel branches and timings.
- X-Ray / CloudWatch service map for the Lambda calls.
- DynamoDB table → the record changes `UPLOADING` → `PROCESSING` → `DONE`.
- Upload a non-image renamed to `.png` → the record becomes `FAILED` and an SNS message is sent.
- Dead-letter queue → empty in normal operation.



## Cost

Everything is pay-per-use and idle cost is close to zero: there is no NAT gateway, no VPC, no provisioned database and no always-on compute. A demo and some testing normally stays within the AWS Free Tier or costs a few cents; check current [AWS pricing](https://aws.amazon.com/pricing/) for your region and run the clean-up script when you are done. CloudFront uses `PriceClass_100` to keep data-transfer costs low.

## Clean Up

```bash
STACK_NAME=image-pipeline AWS_REGION=us-east-1 ./scripts/destroy.sh
```

The script empties the three buckets and deletes the stack.

## Well-Architected Review

| Pillar | What the project does |
|---|---|
| Operational excellence | Infrastructure as code, one-command deploy, execution history in Step Functions, X-Ray tracing |
| Security | Private buckets with default encryption and HTTPS-only bucket policies, CloudFront Origin Access Control, least-privilege IAM per function, pre-signed POST limits type and size, input validation |
| Reliability | Queue buffering, retries with backoff, dead-letter queue, idempotent workflow start, partial batch failure reporting, alarms |
| Performance efficiency | Parallel processing, WebP output, immutable cache headers, CloudFront edge caching |
| Cost optimisation | Serverless pay-per-use, DynamoDB on-demand, S3 lifecycle rules (Standard-IA for originals, Intelligent-Tiering for results), abandoned-upload cleanup with TTL |
| Sustainability | No idle resources; modern compressed image format |

## Limitations and Possible Extensions

 Natural next steps: Amazon Cognito authentication, AWS WAF in front of CloudFront, and per-user galleries.
- The gallery shows the 24 most recent images; add pagination with `LastEvaluatedKey`.
- Only JPEG, PNG and WebP are accepted; animated images are flattened to one frame.
- Add Amazon Rekognition for moderation or auto-tagging as an extra parallel branch.


