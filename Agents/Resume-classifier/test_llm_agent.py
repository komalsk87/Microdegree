import asyncio
import unittest

from llm_agent import (
    CandidateReasoning,
    ResumeInput,
    ReviewFailure,
    SkillEvidence,
    create_review_chain,
    review_resume_batch,
)


class FakeReviewChain:
    def __init__(self, quote: str = "Python") -> None:
        self.quote = quote
        self.active_calls = 0
        self.maximum_active_calls = 0

    async def ainvoke(self, messages: list[tuple[str, str]]) -> CandidateReasoning:
        self.active_calls += 1
        self.maximum_active_calls = max(self.maximum_active_calls, self.active_calls)
        try:
            await asyncio.sleep(0.01)
            return CandidateReasoning(
                matched_required_skills=["Python"],
                missing_required_skills=["SQL"],
                skill_evidence=[SkillEvidence(skill="Python", quote=self.quote)],
                experience_evidence="8 years experience",
                summary="The resume provides explicit Python evidence.",
                caveats=[],
            )
        finally:
            self.active_calls -= 1


class LLMResumeAgentTests(unittest.TestCase):
    def test_strict_groq_chain_is_constructed_without_network_call(self) -> None:
        chain = create_review_chain("not-a-real-key", "openai/gpt-oss-120b")

        self.assertTrue(hasattr(chain, "ainvoke"))
        schema = CandidateReasoning.model_json_schema()
        self.assertEqual(set(schema["required"]), set(schema["properties"]))
        self.assertFalse(schema["additionalProperties"])

    def test_async_reviews_obey_concurrency_and_report_progress(self) -> None:
        chain = FakeReviewChain()
        resumes = [
            ResumeInput(
                candidate_id=f"candidate-{index}",
                filename=f"resume-{index}.txt",
                text="Python developer with 8 years experience.",
            )
            for index in range(4)
        ]
        progress: list[tuple[int, int, str]] = []

        reviews, failures = asyncio.run(
            review_resume_batch(
                chain,
                resumes,
                "Python role",
                ["Python", "SQL"],
                5,
                concurrency=2,
                on_progress=lambda done, total, filename: progress.append(
                    (done, total, filename)
                ),
            )
        )

        self.assertEqual(len(reviews), 4)
        self.assertEqual(failures, [])
        self.assertEqual(chain.maximum_active_calls, 2)
        self.assertEqual(len(progress), 4)
        self.assertEqual({event[1] for event in progress}, {4})

    def test_nonverbatim_llm_evidence_is_reported_as_failure(self) -> None:
        chain = FakeReviewChain(quote="Python skill invented by model")
        resume = ResumeInput(
            candidate_id="candidate-1",
            filename="resume.txt",
            text="Python developer with 8 years experience.",
        )

        reviews, failures = asyncio.run(
            review_resume_batch(
                chain,
                [resume],
                "Python role",
                ["Python", "SQL"],
                5,
            )
        )

        self.assertEqual(reviews, {})
        self.assertEqual(len(failures), 1)
        self.assertIsInstance(failures[0], ReviewFailure)
        self.assertIn("quote", failures[0].message)

    def test_missing_api_key_is_an_explicit_configuration_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "GROQ_API_KEY"):
            create_review_chain("", "openai/gpt-oss-120b")


if __name__ == "__main__":
    unittest.main()
