import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from airweave.platform.sync.pubsub import SyncProgress
from airweave.core.shared_models import SyncJobStatus
from airweave.platform.sync.orchestrator import SyncOrchestrator
from airweave.platform.sync.context import SyncContext

@pytest.mark.asyncio
async def test_sync_progress_lock_refactor():
    """Verify that SyncProgress does not hold the lock during _publish."""
    mock_logger = MagicMock()
    progress = SyncProgress(job_id="test-job", logger=mock_logger)
    
    # Mock _publish to simulate a slow Redis/PubSub call
    original_publish = progress._publish
    publish_called = asyncio.Event()
    
    async def slow_publish():
        publish_called.set()
        await asyncio.sleep(0.1) # Simulate delay
        
    progress._publish = slow_publish
    
    # Start an increment that triggers publish
    progress._publish_threshold = 1
    task1 = asyncio.create_task(progress.increment("inserted", 1))
    
    # Wait for _publish to be called
    await asyncio.wait_for(publish_called.wait(), timeout=1.0)
    
    # While task1 is "publishing", another increment should NOT be blocked by the lock
    # because the lock is only held during the stats update, not during publishing.
    start_time = asyncio.get_event_loop().time()
    await progress.increment("inserted", 1)
    end_time = asyncio.get_event_loop().time()
    
    # If the lock was held during the 0.1s sleep, this increment would take at least 0.1s.
    # We expect it to be much faster.
    assert (end_time - start_time) < 0.05
    
    await task1
    assert progress.stats.inserted == 2

@pytest.mark.asyncio
async def test_orchestrator_cancels_stream_on_error():
    """Verify that SyncOrchestrator cancels the stream on any error."""
    mock_pipeline = MagicMock()
    mock_pool = MagicMock()
    mock_stream = AsyncMock()
    mock_context = MagicMock()
    mock_context.sync_job.id = "test-job"
    
    orchestrator = SyncOrchestrator(
        entity_pipeline=mock_pipeline,
        worker_pool=mock_pool,
        stream=mock_stream,
        sync_context=mock_context
    )
    
    # Simulate an error during processing
    error = ValueError("Processing failed")
    
    with patch.object(orchestrator, "_process_entities", side_effect=error):
        with patch.object(orchestrator, "_start_sync", AsyncMock()):
            with patch.object(orchestrator, "_finalize_progress_and_trackers", AsyncMock()):
                with patch.object(orchestrator, "_handle_sync_failure", AsyncMock()):
                    with pytest.raises(ValueError):
                        await orchestrator.run()
    
    # Verify stream.cancel was called, not just stop
    mock_stream.cancel.assert_awaited_once()
    mock_stream.stop.assert_not_called()
