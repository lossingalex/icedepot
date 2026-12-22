# Design

## Decisions

- **8 at the same time.** On macOS the sync app sets how many downloads run at once (Apple allows 1 to 128 per account folder), and the system keeps the rest waiting, so asking for more does no harm there. Google publishes no number for Drive for desktop. For apps that use its interface it allows about 1,600 downloads per minute and user; 8 small files at once, at half a second each, make about 960.
- **Free space.** The check before the first read already counts every cloud-only file, plus 1 GB. Reading several at once does not raise that total.
- **Results in scan order.** Which of two equal files is uploaded and which is recorded as its copy depends on the order, so it must not depend on which download ended first.
- **Stopping.** Progress and Stop are handled in the calling thread, after each file. The other reads then end at their next megabyte, and no thread is left behind.
- **Files of this computer** stay one at a time: a hard disk reads several files at once more slowly, and reading and hashing from an SSD is already fast.

## Risks

- The delay of a real cloud service was only simulated. If a service refuses downloads when several run, the second try at the end covers it.
