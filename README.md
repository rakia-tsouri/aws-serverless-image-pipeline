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
