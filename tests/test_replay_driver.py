import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


DRIVER_DIR = Path(__file__).resolve().parents[1] / "hw" / "bd" / "zcu216_dma_loopback"
with patch.object(sys, "path", [str(DRIVER_DIR), *sys.path]):
    import check_replay
    import replay_driver as replay


class Registers:
    def __init__(self):
        self.values = {}

    def write(self, offset, value):
        self.values[offset] = value

    def read(self, offset):
        return self.values.get(offset, 0)


class DMAWaitTests(unittest.TestCase):
    def test_busy_poll_yields_before_checking_completion(self):
        send = Mock(error=False, idle=True)
        receive = Mock(error=False, idle=False)
        dma = SimpleNamespace(sendchannel=send, recvchannel=receive)

        def complete_transfer(_interval):
            receive.idle = True

        with patch.object(check_replay.time, "sleep", side_effect=complete_transfer) as sleep:
            check_replay.wait_for_transfer(dma)

        sleep.assert_called_once_with(check_replay.DMA_POLL_SECONDS)
        send.wait.assert_called_once_with()
        receive.wait.assert_called_once_with()


class ReplayDriverTests(unittest.TestCase):
    def setUp(self):
        self.regs = Registers()
        self.route = Registers()
        self.route.read = Mock(return_value=0)
        self.receive = bytearray(replay.INPUT_BYTES)
        receive_channel = Mock()

        def receive_transfer(buffer, *, nbytes):
            receive_channel.transferred = nbytes

        receive_channel.transfer.side_effect = receive_transfer
        self.dma = SimpleNamespace(sendchannel=Mock(), recvchannel=receive_channel)
        self.resize = Mock()
        overlay = SimpleNamespace(replay_regs=self.regs, replay_route=self.route,
                                  dma=self.dma, resize=self.resize)
        self.driver = replay.ReplayDriver(overlay, (bytes(replay.INPUT_BYTES),) * 2,
                                          bytearray(replay.INPUT_BYTES), self.receive)
        wait = patch.object(replay, "wait_for_transfer")
        self.wait = wait.start()
        self.addCleanup(wait.stop)
        clock = patch.object(replay.time, "monotonic", return_value=10.0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def test_bypass_loops_at_requested_rate_and_stops_at_frame_limit(self):
        self.driver.start(3, rate_fps=5, loop=True, bypass=True)
        self.assertEqual(self.route.values[replay.SWITCH_TO_RESIZE], replay.SWITCH_DISABLED)
        self.assertEqual(self.driver.step()[0], 0)
        self.assertIsNone(self.driver.step())
        self.clock.return_value += 1
        self.assertEqual(self.driver.step()[0], 1)
        self.clock.return_value += 1
        self.assertEqual(self.driver.step()[0], 0)
        self.assertEqual(self.driver.snapshot(), replay.ReplayStatus(replay.IDLE, 3, 3, 0))
        self.resize.write.assert_not_called()

    def test_late_polls_do_not_lower_the_rate(self):
        self.driver.start(10, rate_fps=10, loop=True)
        self.assertIsNotNone(self.driver.step())
        # Poll 20 ms after each 100 ms deadline.
        for number in range(1, 5):
            self.clock.return_value = 10.0 + number * 0.1 + (0.02 if number % 2 else 0.001)
            self.assertIsNotNone(self.driver.step(), number)

    def test_stall_does_not_cause_a_burst(self):
        self.driver.start(10, rate_fps=10, loop=True)
        self.driver.step()
        self.clock.return_value = 11.0
        self.assertIsNotNone(self.driver.step())
        self.assertIsNone(self.driver.step())
        self.clock.return_value = 11.099
        self.assertIsNone(self.driver.step())

    def test_output_copy_can_be_skipped(self):
        self.driver.start(1)
        self.assertEqual(self.driver.step(read_output=False), (0, None))
        self.assertEqual(self.driver.snapshot(), replay.ReplayStatus(replay.IDLE, 1, 1, 0))

    def test_stop_prevents_more_dma_and_restart_clears_counters(self):
        self.driver.start(2)
        self.assertEqual(len(self.driver.step()[1]), replay.RESIZED_BYTES)
        with self.assertRaises(RuntimeError):
            self.driver.start(2)
        self.driver.stop()
        self.assertIsNone(self.driver.step())
        self.assertEqual(self.driver.snapshot(), replay.ReplayStatus(replay.IDLE, 1, 1, 0))
        self.driver.start(1)
        self.assertEqual(self.driver.snapshot(), replay.ReplayStatus(replay.ACTIVE, 0, 0, 0))

    def test_transfer_fault_preserves_submitted_and_completed_counts(self):
        self.driver.start(2)
        self.wait.side_effect = TimeoutError("DMA timed out")
        with patch.object(replay, "reset_dma") as reset, self.assertRaises(TimeoutError):
            self.driver.step()
        reset.assert_called_once_with(self.dma)
        self.assertEqual(self.driver.snapshot(), replay.ReplayStatus(replay.FAULT, 1, 0, 1))
        with self.assertRaises(RuntimeError):
            self.driver.start(2)
