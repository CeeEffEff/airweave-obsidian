import asyncio
from unittest.mock import AsyncMock, MagicMock

from airweave.platform.sync.orchestrator import SyncOrchestrator
from airweave.platform.sync.pubsub import SyncProgress


async def test_lock_refactor():
    print("Testing SyncProgress lock refactor...")
    progress = SyncProgress(job_id="test-job", logger=MagicMock())
    progress._publish_threshold = 1

    publish_started = asyncio.Event()
    publish_should_finish = asyncio.Event()

    async def slow_publish():
        publish_started.set()
        await publish_should_finish.wait()
        await asyncio.sleep(0.01)

    progress._publish = slow_publish

    # Trigger publish
    task1 = asyncio.create_task(progress.increment("inserted", 1))
    await publish_started.wait()

    # Try to acquire lock - this should succeed IMMEDIATELY even though publish is running
    print("Attempting to acquire lock while publish is in progress...")
    lock_acquired = False

    try:
        async with asyncio.timeout(0.1):
            async with progress._lock:
                lock_acquired = True
                print("Lock acquired successfully!")
    except asyncio.TimeoutError:
        print("❌ FAILED: Lock was held during publish!")

    assert lock_acquired, "Could not acquire lock during publish!"

    publish_should_finish.set()
    await task1
    print("✅ Lock refactor test passed")


async def test_orchestrator_cancellation():
    print("Testing SyncOrchestrator stream cancellation helper...")
    mock_pipeline = MagicMock()
    mock_pool = AsyncMock()
    mock_stream = AsyncMock()
    mock_context = MagicMock()

    orchestrator = SyncOrchestrator(
        entity_pipeline=mock_pipeline, worker_pool=mock_pool, stream=mock_stream, sync_context=mock_context
    )

    # Mock _wait_for_remaining_tasks to avoid actual waiting
    orchestrator._wait_for_remaining_tasks = AsyncMock()

    # Test 1: Cancellation with no error (graceful stop)
    print("Verifying graceful stop when no error...")
    await orchestrator._finalize_stream_and_tasks(mock_stream, None, set())
    assert mock_stream.stop.called, "Stream.stop() was not called on success!"
    assert not mock_stream.cancel.called, "Stream.cancel() was unexpectedly called!"

    mock_stream.reset_mock()

    # Test 2: Cancellation with error (immediate cancel)
    print("Verifying immediate cancel when error occurred...")
    await orchestrator._finalize_stream_and_tasks(mock_stream, ValueError("fail"), set())
    assert mock_stream.cancel.called, "Stream.cancel() was not called on error!"
    assert not mock_stream.stop.called, "Stream.stop() was unexpectedly called on error!"

    print("✅ Orchestrator cancellation test passed")


async def main():
    await test_lock_refactor()
    await test_orchestrator_cancellation()


if __name__ == "__main__":
    asyncio.run(main())
