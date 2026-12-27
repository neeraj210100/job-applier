"""Built-in demo board data and sample resume used by the demo/quickstart flow."""

from __future__ import annotations

SAMPLE_RESUME_TEXT = """AARAV SHARMA
Bengaluru, Karnataka, India | aarav.sharma@example.com | +91 98765 43210
linkedin.com/in/aaravsharma | github.com/aaravsharma | aaravsharma.dev

SUMMARY
Backend engineer with 5 years of experience designing and shipping Python services, REST APIs and event-driven data pipelines. Comfortable owning a service end to end: data model, API design, testing, deployment on AWS and production observability. Collaborative teammate who enjoys mentoring and working closely with product and data teams.

SKILLS
Languages: Python, SQL, TypeScript, JavaScript, Bash
Backend: FastAPI, Django, REST APIs, Microservices, System Design, gRPC
Data & Messaging: PostgreSQL, Redis, Apache Kafka, Elasticsearch, Data Modeling
Cloud & DevOps: AWS, Docker, Kubernetes, Terraform, CI/CD, GitHub Actions, Linux, Monitoring (Prometheus, Grafana)
Frontend: React, HTML, CSS

EXPERIENCE
Senior Backend Engineer — Indigo Cloud, Bengaluru | Jan 2024 – Present
• Designed and shipped multi-tenant REST APIs in Python and FastAPI that serve 4M+ requests per day with p99 latency under 120 ms.
• Led the migration of a monolithic billing workflow to event-driven microservices using Kafka and Redis, cutting failed payments by 38%.
• Modeled PostgreSQL schemas and tuned queries and indexes for a 2 TB analytics store, reducing reporting jobs from 25 minutes to under 4 minutes.
• Built CI/CD pipelines with GitHub Actions and Terraform on AWS, and containerised services with Docker and Kubernetes; introduced Prometheus dashboards and alerting for on-call.
• Mentored four engineers, ran design reviews and partnered with product managers to scope quarterly roadmaps.

Software Engineer — Finch Labs, Pune | Jul 2021 – Dec 2023
• Built customer onboarding APIs with Django REST Framework and PostgreSQL, handling 50k+ signups per month.
• Implemented a Kafka-based notification pipeline and Redis caching layer, reducing average API response time by 45%.
• Wrote integration tests and set up automated deployments to AWS, improving release frequency from fortnightly to twice a week.
• Developed internal dashboards with React and TypeScript used by support and operations teams.

EDUCATION
B.Tech in Computer Science — Pune Institute of Technology | 2017 – 2021
CGPA: 8.6/10

PROJECTS
Resume Matcher — Open-source side project
• Built a Python and FastAPI service that ranks job descriptions against a resume using TF-IDF and skill extraction, with a React front end.
• Added Docker Compose setup and GitHub Actions CI; 300+ GitHub stars.

CERTIFICATIONS
AWS Certified Solutions Architect – Associate (2023)
"""


DEMO_JOBS: list[dict] = [
    {
        "slug": "senior-backend-engineer-nimbus",
        "title": "Senior Backend Engineer",
        "company": "Nimbus Cloud",
        "location": "Bengaluru, Karnataka (Hybrid)",
        "remote": False,
        "employment_type": "Full-time",
        "salary": "₹28–38 LPA",
        "tags": ["Python", "FastAPI", "AWS", "Kafka", "PostgreSQL"],
        "posted_at": "2026-12-18",
        "description": """About the role
Nimbus Cloud is hiring a Senior Backend Engineer to design and scale the billing and usage platform that powers thousands of businesses. You will own services end to end and work with product, data and platform teams.

What you'll do
- Design and build REST APIs and event-driven microservices in Python and FastAPI.
- Model transactional data in PostgreSQL and use Redis for caching and rate limiting.
- Build reliable Kafka pipelines that process millions of billing events per day.
- Deploy services on AWS with Docker, Kubernetes, Terraform and CI/CD pipelines.
- Define service-level objectives, add monitoring and lead incident reviews.
- Mentor engineers and contribute to system design and architecture reviews.

What we're looking for
- 5+ years of backend engineering experience with Python.
- Strong experience with FastAPI or similar frameworks, REST APIs and microservices.
- Production experience with PostgreSQL, Redis and Apache Kafka.
- Hands-on experience with AWS, Docker, Kubernetes and CI/CD.
- Solid understanding of system design, reliability and observability.
- Clear communication and experience collaborating with product managers.

Nice to have
- Experience with Terraform, gRPC and GraphQL.
- Prior work on billing, payments or fintech systems.""",
    },
    {
        "slug": "backend-engineer-payments-orbit",
        "title": "Backend Engineer (Python)",
        "company": "Orbit Payments",
        "location": "India (Remote)",
        "remote": True,
        "employment_type": "Full-time",
        "salary": "₹22–32 LPA",
        "tags": ["Python", "Django", "PostgreSQL", "Redis", "AWS"],
        "posted_at": "2026-12-20",
        "description": """About the role
Orbit Payments is looking for a Backend Engineer to help build a payments infrastructure used across South-East Asia. This is a remote-first role open to candidates based in India.

What you'll do
- Build and maintain payment APIs and internal services using Python and Django.
- Design PostgreSQL schemas with strong consistency guarantees and use Redis for idempotency and caching.
- Integrate with banking partners and payment gateways through REST APIs and webhooks.
- Run services on AWS with Docker and maintain automated testing and CI/CD.
- Partner with product and compliance teams to ship features safely.

What we're looking for
- 3+ years of experience in backend development with Python.
- Experience with Django, PostgreSQL and REST API design.
- Familiarity with Redis, Docker and cloud infrastructure (AWS).
- Understanding of microservices and event-driven architectures.
- Strong debugging skills and a bias for writing well-tested code.

Nice to have
- Experience with Apache Kafka, Terraform or Kubernetes.
- Exposure to payments, fintech or high-volume transaction systems.""",
    },
    {
        "slug": "platform-engineer-greengrid",
        "title": "Platform Engineer (DevOps)",
        "company": "GreenGrid Energy",
        "location": "Remote (India)",
        "remote": True,
        "employment_type": "Full-time",
        "salary": "₹20–30 LPA",
        "tags": ["AWS", "Kubernetes", "Terraform", "CI/CD", "Linux"],
        "posted_at": "2026-12-15",
        "description": """About the role
GreenGrid Energy is building software for distributed solar and battery assets. As a Platform Engineer you will make our engineering teams faster and our systems more reliable.

What you'll do
- Operate and harden our AWS infrastructure using Terraform and infrastructure as code.
- Run Kubernetes clusters and help teams deploy services with Docker and CI/CD.
- Build internal tooling and automation in Python and Bash.
- Improve observability with Prometheus, Grafana and thoughtful alerting.
- Champion security, cost efficiency and reliability practices across engineering.

What we're looking for
- 4+ years of experience in platform, DevOps or site reliability roles.
- Strong hands-on experience with AWS, Kubernetes, Docker and Terraform.
- Solid Linux fundamentals and scripting skills in Python or Bash.
- Experience building CI/CD pipelines and monitoring production systems.
- A pragmatic, collaborative approach and strong communication skills.

Nice to have
- Experience with Kafka or other data streaming platforms.
- Exposure to IoT or energy systems.""",
    },
    {
        "slug": "data-engineer-lumen",
        "title": "Data Engineer",
        "company": "Lumen Health",
        "location": "Hyderabad (Remote-friendly)",
        "remote": True,
        "employment_type": "Full-time",
        "salary": "₹20–30 LPA",
        "tags": ["Python", "SQL", "Airflow", "Spark", "dbt"],
        "posted_at": "2026-12-19",
        "description": """About the role
Lumen Health is looking for a Data Engineer to build the pipelines that turn clinical and operational data into trusted datasets for analytics and machine learning.

What you'll do
- Build and orchestrate ETL and ELT pipelines with Airflow, dbt and Apache Spark.
- Write production-grade SQL and model data in Snowflake following data modeling best practices.
- Develop Python frameworks and reusable components for ingestion and data quality checks.
- Work with AWS services and Kafka streams to move data reliably from source systems.
- Partner with analysts and data scientists to understand requirements and improve data freshness.

What we're looking for
- 3+ years of experience in data engineering or a closely related role.
- Strong SQL skills and hands-on experience with Python.
- Experience with Airflow, dbt and Spark or similar distributed processing tools.
- Familiarity with Snowflake, PostgreSQL or another cloud data warehouse.
- Experience with AWS, Docker and CI/CD for data pipelines.

Nice to have
- Experience with data visualization tools such as Tableau or Power BI.
- Healthcare or life sciences domain knowledge.""",
    },
    {
        "slug": "full-stack-engineer-pixelforge",
        "title": "Full-Stack Engineer (React + Python)",
        "company": "PixelForge",
        "location": "Bengaluru, Karnataka (Hybrid)",
        "remote": False,
        "employment_type": "Full-time",
        "salary": "₹18–28 LPA",
        "tags": ["React", "TypeScript", "Python", "FastAPI", "PostgreSQL"],
        "posted_at": "2026-12-21",
        "description": """About the role
PixelForge builds collaboration tools for design teams. We are looking for a Full-Stack Engineer to ship features across our React front end and Python back end.

What you'll do
- Build responsive product experiences with React, TypeScript, HTML and CSS.
- Design and implement REST APIs in Python using FastAPI and PostgreSQL.
- Own features from database schema and API design through to front-end polish and deployment.
- Containerise and deploy services with Docker on AWS, and improve our CI/CD workflows.
- Write tests, review code and collaborate closely with designers and product managers.

What we're looking for
- 3+ years of full-stack or backend-focused product engineering experience.
- Strong React and TypeScript skills, and solid Python experience.
- Experience with FastAPI or Django, PostgreSQL and REST API design.
- Familiarity with Docker, AWS and modern CI/CD practices.
- A product mindset and clear written communication.

Nice to have
- Experience with Redis, Kafka, Next.js or Tailwind CSS.
- Interest in design tools, accessibility and UI/UX craft.""",
    },
    {
        "slug": "frontend-engineer-pixelforge",
        "title": "Frontend Engineer (React)",
        "company": "PixelForge",
        "location": "Remote (India)",
        "remote": True,
        "employment_type": "Full-time",
        "salary": "₹16–24 LPA",
        "tags": ["React", "TypeScript", "JavaScript", "Next.js", "CSS"],
        "posted_at": "2026-12-17",
        "description": """About the role
PixelForge is hiring a Frontend Engineer to help craft a fast, accessible canvas and dashboard experience for design teams around the world.

What you'll do
- Build complex interfaces in React and TypeScript with clean, reusable components.
- Improve performance, accessibility and responsiveness across browsers.
- Work with our design system in Figma to deliver polished UI/UX.
- Consume REST APIs and GraphQL endpoints, and collaborate with backend engineers.
- Add automated tests and contribute to our CI/CD pipeline.

What we're looking for
- 3+ years of frontend engineering experience with React and TypeScript.
- Strong JavaScript, HTML and CSS fundamentals.
- Experience with Next.js, state management and front-end testing.
- Familiarity with accessibility standards (WCAG) and performance profiling.
- Good communication and comfort working in a remote team.

Nice to have
- Experience with Tailwind CSS, Playwright or Cypress.
- Backend experience with Python or Node.js.""",
    },
    {
        "slug": "machine-learning-engineer-acme",
        "title": "Machine Learning Engineer",
        "company": "Acme AI",
        "location": "Remote (India)",
        "remote": True,
        "employment_type": "Full-time",
        "salary": "₹25–40 LPA",
        "tags": ["Python", "PyTorch", "LLM", "NLP", "MLOps"],
        "posted_at": "2026-12-22",
        "description": """About the role
Acme AI builds assistants that help support teams resolve customer conversations faster. We are looking for a Machine Learning Engineer to own model training, evaluation and deployment.

What you'll do
- Fine-tune and evaluate large language models (LLM) and NLP models using PyTorch and Hugging Face.
- Build retrieval augmented generation (RAG) pipelines, prompt evaluation harnesses and guardrails.
- Design data collection and labelling workflows in Python, SQL and Pandas.
- Deploy models with MLOps best practices, Docker, Kubernetes and AWS.
- Define metrics and run experiments with the product and data teams.

What we're looking for
- 3+ years of experience building and deploying machine learning systems.
- Strong Python skills and hands-on experience with PyTorch or TensorFlow.
- Experience with NLP, deep learning and modern LLM evaluation.
- Familiarity with vector databases, embeddings and RAG architectures.
- Experience with Docker, AWS and production monitoring.

Nice to have
- Experience with recommendation systems, model quantization or vLLM.
- Open-source contributions or published research.""",
    },
    {
        "slug": "product-manager-lumen",
        "title": "Product Manager — Growth",
        "company": "Lumen Health",
        "location": "Bengaluru, Karnataka",
        "remote": False,
        "employment_type": "Full-time",
        "salary": "₹22–32 LPA",
        "tags": ["Product Management", "A/B Testing", "Roadmapping", "SQL"],
        "posted_at": "2026-12-16",
        "description": """About the role
Lumen Health is looking for a Product Manager to own growth experiments across our patient onboarding journey.

What you'll do
- Define the product roadmap and write clear user stories and acceptance criteria.
- Run A/B testing and experimentation programs with design and engineering.
- Use data analysis and SQL to size opportunities and measure impact.
- Lead stakeholder management across sales, operations and clinical teams.
- Champion agile ways of working and a customer-centric product strategy.

What we're looking for
- 4+ years of product management experience in consumer or healthcare software.
- Strong analytical skills with experience in data analysis and experimentation.
- Excellent communication and stakeholder management skills.
- Experience with roadmapping, requirements gathering and go-to-market planning.
- Familiarity with Jira, agile and scrum processes.

Nice to have
- Experience with Tableau, Looker or Power BI dashboards.
- Background in health tech or clinical operations.""",
    },
    {
        "slug": "account-executive-acme",
        "title": "Enterprise Account Executive",
        "company": "Acme AI",
        "location": "Mumbai, Maharashtra",
        "remote": False,
        "employment_type": "Full-time",
        "salary": "₹18–26 LPA + commission",
        "tags": ["Enterprise Sales", "CRM", "Salesforce", "Negotiation"],
        "posted_at": "2026-12-14",
        "description": """About the role
Acme AI is looking for an Enterprise Account Executive to own new business revenue with large support and CX organisations.

What you'll do
- Own the full sales cycle from prospecting to negotiation and close.
- Build relationships with senior stakeholders and run discovery and product demos.
- Manage an accurate pipeline in Salesforce and maintain CRM hygiene.
- Partner with marketing on go-to-market campaigns and account-based outreach.
- Negotiate commercial terms and coordinate with legal and customer success.

What we're looking for
- 5+ years of B2B SaaS enterprise sales experience, consistently exceeding quota.
- Experience selling AI, support or customer success software.
- Strong account management, communication and negotiation skills.
- Proficiency with Salesforce, HubSpot or similar CRM tools.
- Willingness to travel and work from our Mumbai office.

Nice to have
- Experience with MEDDIC or value selling methodologies.""",
    },
    {
        "slug": "financial-analyst-greengrid",
        "title": "Financial Analyst",
        "company": "GreenGrid Energy",
        "location": "New Delhi, Delhi",
        "remote": False,
        "employment_type": "Full-time",
        "salary": "₹10–16 LPA",
        "tags": ["Financial Modeling", "Excel", "FP&A", "Accounting"],
        "posted_at": "2026-12-13",
        "description": """About the role
GreenGrid Energy is looking for a Financial Analyst to support project finance and corporate planning for utility-scale solar projects.

What you'll do
- Build and maintain financial models and project valuation scenarios in Excel.
- Prepare monthly financial analysis, variance reports and board materials.
- Support budgeting, forecasting and FP&A cycles in partnership with business heads.
- Work with accounting and auditing teams on statutory reporting under IFRS.
- Analyse working capital, cash flow and return metrics for new investments.

What we're looking for
- 2+ years of experience in financial analysis, investment banking or corporate finance.
- Strong financial modeling and Excel skills; familiarity with Power BI is a plus.
- Understanding of accounting principles and financial statements.
- Experience with taxation and regulatory compliance is helpful.
- Attention to detail and strong communication skills.

Nice to have
- CA, CFA or MBA in Finance.
- Experience in renewable energy or infrastructure finance.""",
    },
]

DEMO_JOBS_BY_SLUG: dict[str, dict] = {j["slug"]: j for j in DEMO_JOBS}
