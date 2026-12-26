"""What a member takes away of the polls they answered, in the export of their data."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.portal.poll import Poll, PollAnswer


async def export_answers(db: AsyncSession, user_id: int) -> list[dict]:
    """``answers`` is empty for an anonymous poll, whose answers have no name even here, and once an
    administrator took theirs out."""
    rows = await db.execute(
        select(Poll.id, Poll.question, Poll.options, Poll.anonymous, PollAnswer.value)
        .join(PollAnswer, PollAnswer.poll_id == Poll.id)
        .where(PollAnswer.user_id == user_id).order_by(Poll.id)
    )
    return [
        {
            "poll_id": poll_id,
            "question": question,
            "anonymous": anonymous,
            "answers": value and [options[pick] for pick in value["picks"] if pick < len(options)],
            "text": value and value.get("text"),
        }
        for poll_id, question, options, anonymous, value in rows
    ]
