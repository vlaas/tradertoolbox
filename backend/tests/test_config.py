"""Configuration loading (GEN-08)."""

import re
from datetime import UTC, date, datetime, time
from pathlib import Path

import pytest
from pydantic import BaseModel

from s3t.config import (
    DEFAULT_PATH,
    ENV_VAR,
    BrokerConfig,
    CalendarConfig,
    Config,
    ConfigError,
    RatesConfig,
    find_config,
    load_config,
)

REPO = Path(__file__).resolve().parents[2]
EXAMPLE = REPO / "config" / "s3t.example.toml"

VALID = """
[server]
listen_address = "{address}"
port = 8740

[paths]
env_file = "secrets.env"
data_dir = "data"
state_file = "/abs/state.sqlite"
"""


def write(tmp_path: Path, text: str, name: str = "s3t.toml") -> Path:
    path = tmp_path / name
    path.write_text(text)
    return path


def test_example_file_loads() -> None:
    config = load_config(EXAMPLE)
    assert config.server.listen_address == "127.0.0.1"
    assert config.paths.env_file == (EXAMPLE.parent / "../.env")
    assert config.paths.t3_root is None


@pytest.mark.parametrize("section", sorted(set(Config.model_fields) - {"source"}))
def test_example_documents_every_key(section: str) -> None:
    """Every section, so that one added later is covered too. Keys are looked for below their
    own heading."""
    blocks = re.split(r"^\[(\w+)\]$", EXAMPLE.read_text(), flags=re.MULTILINE)
    text = dict(zip(blocks[1::2], blocks[2::2], strict=True))[section]
    model = Config.model_fields[section].annotation
    assert isinstance(model, type) and issubclass(model, BaseModel)
    for key in model.model_fields:
        assert re.search(rf"^#?\s*{key}\s*=", text, re.MULTILINE), f"{key} not in the example"


def test_the_examples_commented_keys_are_the_defaults(tmp_path: Path) -> None:
    """The optional sections with every comment mark removed from the keys still load, and a
    key that the example shows with its default has that default."""
    text = re.sub(r"^# (\w+ = )", r"\1", EXAMPLE.read_text(), flags=re.MULTILINE)
    shown, plain = load_config(write(tmp_path, text)), load_config(EXAMPLE)
    sections = ("stream", "subscriptions", "rates", "login", "store", "process")
    for section in (*sections, "dividends", "numerics", "surface"):
        assert getattr(shown, section) == getattr(plain, section), section
    # These three have no default to show.
    own = {"recording", "fake_start", "account_nickname"}
    assert shown.broker.model_dump(exclude=own) == plain.broker.model_dump(exclude=own)
    assert (shown.broker.recording, shown.broker.account_nickname) == ("NAME", "main")
    assert shown.calendar.closures == [date(2025, 1, 9)] and plain.calendar.closures == []
    assert shown.paths.backups.name == plain.paths.backups.name == "backups"


def test_search_order(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    given = tmp_path / "given.toml"
    from_env = tmp_path / "env.toml"
    assert find_config(given, {ENV_VAR: str(from_env)}) == given
    assert find_config(None, {ENV_VAR: str(from_env)}) == from_env
    assert find_config(None, {}) == DEFAULT_PATH

    (tmp_path / "config").mkdir()
    write(tmp_path / "config", VALID.format(address="127.0.0.1"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(ENV_VAR, raising=False)
    assert load_config().source == tmp_path / "config" / "s3t.toml"


def test_relative_paths_follow_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path, VALID.format(address="127.0.0.1"))
    monkeypatch.chdir(REPO)  # elsewhere: the result must not depend on the current directory
    config = load_config(path)
    assert config.paths.env_file == tmp_path / "secrets.env"
    assert config.paths.data_dir == tmp_path / "data"
    assert config.paths.state_file == Path("/abs/state.sqlite")


def test_home_is_expanded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    text = VALID.format(address="127.0.0.1") + 't3_root = "~/t3"\n'
    config = load_config(write(tmp_path, text))
    assert config.paths.t3_root == tmp_path / "t3"


@pytest.mark.parametrize("address", ["192.0.2.10", "::1", "2001:db8::1"])
def test_one_address_is_accepted(tmp_path: Path, address: str) -> None:
    assert load_config(write(tmp_path, VALID.format(address=address))).server.listen_address


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "0:0:0:0:0:0:0:0", "localhost", ""])
def test_wildcards_and_names_are_refused(tmp_path: Path, address: str) -> None:
    with pytest.raises(ConfigError, match="listen_address"):
        load_config(write(tmp_path, VALID.format(address=address)))


def test_unknown_key_is_refused(tmp_path: Path) -> None:
    text = VALID.format(address="127.0.0.1").replace("port =", "prot = 1\nport =")
    with pytest.raises(ConfigError, match=r"server\.prot"):
        load_config(write(tmp_path, text))


@pytest.mark.parametrize("port", ["0", "65536", '"8740"'])
def test_port_range(tmp_path: Path, port: str) -> None:
    text = VALID.format(address="127.0.0.1").replace("port = 8740", f"port = {port}")
    with pytest.raises(ConfigError, match="port"):
        load_config(write(tmp_path, text))


@pytest.mark.parametrize("name", ["trader.example.internal", "host-1"])
def test_host_name_accepted(tmp_path: Path, name: str) -> None:
    text = VALID.format(address="127.0.0.1").replace("port =", f'host_name = "{name}"\nport =')
    assert load_config(write(tmp_path, text)).server.host_name == name


@pytest.mark.parametrize("name", ["http://trader", "trader:8740", "trader/x", "-bad", ""])
def test_host_name_refused(tmp_path: Path, name: str) -> None:
    text = VALID.format(address="127.0.0.1").replace("port =", f'host_name = "{name}"\nport =')
    with pytest.raises(ConfigError, match="host_name"):
        load_config(write(tmp_path, text))


def test_missing_section(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="paths"):
        load_config(write(tmp_path, '[server]\nlisten_address = "127.0.0.1"\nport = 1\n'))


def test_missing_file_names_the_example(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="s3t.example.toml"):
        load_config(tmp_path / "absent.toml")


def test_invalid_toml(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(write(tmp_path, "[server\n"))


def test_errors_do_not_echo_values(tmp_path: Path) -> None:
    canary = "canary-value-7f3a"
    text = VALID.format(address="127.0.0.1").replace("port = 8740", f'port = "{canary}"')
    with pytest.raises(ConfigError) as info:
        load_config(write(tmp_path, text))
    assert canary not in str(info.value)


def test_broker_section_is_optional(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, VALID.format(address="127.0.0.1")))
    assert config.broker == BrokerConfig()
    assert (config.broker.rest_rate, config.broker.rest_burst) == (2.0, 4)


def test_broker_section(tmp_path: Path) -> None:
    text = VALID.format(address="127.0.0.1") + "\n[broker]\nrest_rate = 1\nrest_burst = 2\n"
    config = load_config(write(tmp_path, text))
    assert (config.broker.rest_rate, config.broker.rest_burst) == (1.0, 2)


@pytest.mark.parametrize("line", ["rest_rate = 0", "rest_burst = 0", 'rest_rate = "2"', "x = 1"])
def test_broker_section_refused(tmp_path: Path, line: str) -> None:
    text = VALID.format(address="127.0.0.1") + f"\n[broker]\n{line}\n"
    with pytest.raises(ConfigError, match="broker"):
        load_config(write(tmp_path, text))


def test_stream_and_subscription_sections(tmp_path: Path) -> None:
    base = (
        '[server]\nlisten_address = "127.0.0.1"\nport = 8740\n'
        '[paths]\nenv_file = ".env"\ndata_dir = "data"\nstate_file = "data/state.sqlite"\n'
    )
    file = tmp_path / "s3t.toml"
    file.write_text(base)
    config = load_config(file)
    assert config.stream.aggregation_period == 0.5 and config.stream.stall_after == 60.0
    subs = config.subscriptions
    assert (subs.budget, subs.candle_budget, subs.change_budget) == (10_000, 95, 8_000)
    # The hold of a released pair and the bound on such pairs (SUB-04; decided 2026-12-02).
    assert (subs.hold_s, subs.most_released) == (15.0, 1_000)
    # The rest of a pair that follows a control that moves (decided 2026-12-02; WP-1.4D).
    assert subs.rest_s == 1.0
    assert config.paths.recordings_dir == tmp_path / "data" / "recordings"

    file.write_text(
        base + "[stream]\nstall_after = 30.0\n[subscriptions]\nlimit = 25000\nreserve = 5000\n"
        "hold_s = 0.0\nmost_released = 0\n"
    )
    config = load_config(file)
    assert config.stream.stall_after == 30.0 and config.subscriptions.budget == 20_000
    assert (config.subscriptions.hold_s, config.subscriptions.most_released) == (0.0, 0)

    for section in (
        "[subscriptions]\nreserve = 11000\n",
        "[subscriptions]\ncandle_reserve = 101\n",
        "[subscriptions]\nchange_reserve = 9950\n",
        "[subscriptions]\nhold_s = -1.0\n",
        "[subscriptions]\nmost_released = -1\n",
        "[stream]\nstall_after = 1.0\n",
        "[stream]\nperiod = 1.0\n",
    ):
        file.write_text(base + section)
        with pytest.raises(ConfigError):
            load_config(file)


def test_calendar_and_rates_sections(tmp_path: Path) -> None:
    base = VALID.format(address="127.0.0.1")
    config = load_config(write(tmp_path, base))
    assert config.calendar == CalendarConfig() and config.rates == RatesConfig()
    assert config.paths.rates_dir == tmp_path / "data" / "rates"
    assert config.paths.backups == Path("/abs/backups")

    more = (
        "[calendar]\nclosures = [2027-01-09, 2027-03-01]\n"
        "[rates]\ndownload = false\nrefresh_hours = 24\nflat_rate = 0.035\n"
    )
    config = load_config(write(tmp_path, base + more))
    assert config.calendar.closures == [date(2027, 1, 9), date(2027, 3, 1)]
    assert (config.rates.download, config.rates.refresh_hours) == (False, 24.0)
    assert config.rates.flat_rate == 0.035

    with_dir = base.replace("[paths]", '[paths]\nbackup_dir = "copies"')
    assert load_config(write(tmp_path, with_dir)).paths.backups == tmp_path / "copies"


@pytest.mark.parametrize(
    "lines",
    [
        '[calendar]\nclosures = ["2027-01-09"]',
        "[calendar]\nclosures = [2027-01-09T00:00:00Z]",
        "[calendar]\nclosed = [2027-01-09]",
        "[rates]\nflat_rate = 4.0",  # a percentage where a fraction belongs
        "[rates]\nrefresh_hours = 0.1",
        '[rates]\ndownload = "no"',
    ],
)
def test_calendar_and_rates_sections_refused(tmp_path: Path, lines: str) -> None:
    with pytest.raises(ConfigError, match=r"calendar|rates"):
        load_config(write(tmp_path, VALID.format(address="127.0.0.1") + lines + "\n"))


def test_the_choice_of_broker(tmp_path: Path) -> None:
    base = VALID.format(address="127.0.0.1")
    assert load_config(write(tmp_path, base)).broker.source == "live"  # by default (GEN-11)
    more = '[broker]\nsource = "replay"\nrecording = "spy-2026-11-24"\n'
    broker = load_config(write(tmp_path, base + more)).broker
    assert (broker.source, broker.recording) == ("replay", "spy-2026-11-24")
    more = '[broker]\nsource = "fake"\nfake_start = 2026-11-20T10:00:00-05:00\n'
    broker = load_config(write(tmp_path, base + more + 'recording = "kept"\n')).broker
    assert broker.fake_start == datetime(2026, 11, 20, 15, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "lines",
    [
        'source = "replay"',  # which recording?
        'source = "paper"',
        'recording = "../elsewhere"',
        'recording = ""',
        "fake_start = 2026-11-20T15:00:00",  # an instant states its offset (GEN-10)
        'account_nickname = " "',
    ],
)
def test_the_choice_of_broker_refused(tmp_path: Path, lines: str) -> None:
    text = VALID.format(address="127.0.0.1") + f"[broker]\n{lines}\n"
    with pytest.raises(ConfigError, match="broker"):
        load_config(write(tmp_path, text))


@pytest.mark.parametrize("nickname", ["5WZ99173", "acct 12345", "1234567890"])
def test_the_nickname_is_not_the_account_number(tmp_path: Path, nickname: str) -> None:
    """GEN-03, against the likely mistake: five digits in a row. The error does not repeat it."""
    text = VALID.format(address="127.0.0.1") + f'[broker]\naccount_nickname = "{nickname}"\n'
    with pytest.raises(ConfigError, match="not the account number") as info:
        load_config(write(tmp_path, text))
    assert nickname not in str(info.value)


@pytest.mark.parametrize("nickname", ["Roth 2025", "IRA 12 34 56", "main", "Ärisaldo"])
def test_a_nickname_may_have_some_digits(tmp_path: Path, nickname: str) -> None:
    text = VALID.format(address="127.0.0.1") + f'[broker]\naccount_nickname = "{nickname}"\n'
    assert load_config(write(tmp_path, text)).broker.account_nickname == nickname


@pytest.mark.parametrize(
    ("server", "origins"),
    [
        ('listen_address = "192.0.2.10"\nport = 8740', {"http://192.0.2.10:8740"}),
        ('listen_address = "::1"\nport = 8740', {"http://[::1]:8740"}),
        ('listen_address = "192.0.2.10"\nport = 80', {"http://192.0.2.10"}),
        (
            'listen_address = "192.0.2.10"\nport = 8740\nhost_name = "Trader.Example.Internal."',
            {"http://192.0.2.10:8740", "http://trader.example.internal:8740"},
        ),
    ],
)
def test_the_origins_are_written_as_browsers_write_them(
    tmp_path: Path, server: str, origins: set[str]
) -> None:
    paths = VALID.format(address="x").split("[paths]")[1]
    config = load_config(write(tmp_path, f"[server]\n{server}\n[paths]{paths}"))
    assert config.server.origins == origins


@pytest.mark.parametrize(
    "lines",
    [
        "[login]\nsession_hours = 0",
        "[login]\nsession_hours = 8761",
        "[store]\ndaily_copy = 1",
        "[process]\nmemory_bound_mb = 63",
        '[process]\nmemory_bound_mb = "1024"',
    ],
)
def test_login_store_and_process_sections_refused(tmp_path: Path, lines: str) -> None:
    with pytest.raises(ConfigError, match=r"login|store|process"):
        load_config(write(tmp_path, VALID.format(address="127.0.0.1") + lines + "\n"))


def test_the_sections_of_the_surface_package(tmp_path: Path) -> None:
    """WP-1.1: dividends, the pool and the surface fit."""
    plain = load_config(write(tmp_path, VALID.format(address="127.0.0.1")))
    assert (plain.dividends.default_frequency, plain.dividends.frequency) == (4, {})
    assert plain.numerics.workers == 2
    assert (plain.surface.refresh_s, plain.surface.most_helpers) == (30.0, 6)
    assert plain.surface.max_rmse_share == 0.025
    more = (
        "[dividends]\ndefault_frequency = 2\nfrequency = { O = 12, SCHD = 4 }\n"
        "[numerics]\nworkers = 4\n"
        "[surface]\nrefresh_s = 60.0\ncore_strikes = 8\nwing_strikes = 40\n"
        "wing_deviations = 2.5\nput_deviations = 4.0\nmost_helpers = 2\nmax_rmse_share = 0.05\n"
    )
    config = load_config(write(tmp_path, VALID.format(address="127.0.0.1") + more))
    assert config.dividends.frequency == {"O": 12, "SCHD": 4}
    assert config.dividends.default_frequency == 2 and config.numerics.workers == 4
    assert config.surface.model_dump() == {
        "refresh_s": 60.0,
        "max_age_s": 300.0,  # the default: a fit is made again by its age (WP-1.5R)
        "core_strikes": 8,
        "wing_strikes": 40,
        "wing_deviations": 2.5,
        "put_deviations": 4.0,
        "most_helpers": 2,
        "max_rmse_share": 0.05,
    }
    # `max_dte` went on 2026-12-03 (WP-1.4D): a view says which expirations it needs. A file
    # that still sets it is refused, and not read as if it still meant something.
    with pytest.raises(ConfigError, match="max_dte"):
        load_config(
            write(tmp_path, VALID.format(address="127.0.0.1") + "[surface]\nmax_dte = 90\n")
        )


def test_the_section_of_the_chain(tmp_path: Path) -> None:
    """WP-1.2: the chain's views."""
    plain = load_config(write(tmp_path, VALID.format(address="127.0.0.1")))
    assert plain.chain.model_dump() == {
        "stale_after_s": 120.0,
        "around_strikes": 20,
        "most_strikes": 120,
        "most_windows": 8,
        "most_listed": 40,
        "list_quotes": "view",
        "broker_greeks": "failed",
        "margin_views": 1.0,
        "stops_within_days": 7,
    }
    assert plain.interest.model_dump() == {
        "batch": 200,
        "wait_s": 5.0,
        "retry_s": 600.0,
        "change_share": 0.5,
        "turn": time(7, 45),
    }
    more = "[chain]\nstale_after_s = 30.0\nmost_strikes = 60\n"
    config = load_config(write(tmp_path, VALID.format(address="127.0.0.1") + more))
    assert (config.chain.stale_after_s, config.chain.most_strikes) == (30.0, 60)
    # The chain's own grace period went on 2026-12-03 (WP-1.4D): a file that still sets it is
    # refused, and not read as if it still meant something.
    with pytest.raises(ConfigError, match="grace_s"):
        load_config(
            write(tmp_path, VALID.format(address="127.0.0.1") + "[chain]\ngrace_s = 60.0\n")
        )
    with pytest.raises(ConfigError, match="chain"):
        load_config(
            write(tmp_path, VALID.format(address="127.0.0.1") + "[chain]\nmost_strikes = 5\n")
        )


def test_the_section_of_the_tickets(tmp_path: Path) -> None:
    """WP-1.3: the bounds of a ticket and of its grid, and the broker of the margin rules."""
    plain = load_config(write(tmp_path, VALID.format(address="127.0.0.1")))
    assert plain.ticket.model_dump() == {
        "most_legs": 16,
        "grid_prices": 400,
        "grid_dates": 100,
        "grid_values": 120_000,
        "margin": "tastytrade",
        "dated_s": 15.0,
    }
    more = '[ticket]\nmost_legs = 8\nmargin = "ibkr"\n'
    config = load_config(write(tmp_path, VALID.format(address="127.0.0.1") + more))
    assert (config.ticket.most_legs, config.ticket.margin) == (8, "ibkr")
    for bad in ("most_legs = 0", 'margin = "schwab"', "grid_values = 10", "legs = 4"):
        with pytest.raises(ConfigError, match="ticket"):
            load_config(write(tmp_path, VALID.format(address="127.0.0.1") + f"[ticket]\n{bad}\n"))


@pytest.mark.parametrize(
    ("text", "section"),
    [
        ("[dividends]\ndefault_frequency = 0", "dividends"),
        ("[dividends]\nfrequency = { O = 13 }", "dividends"),
        ("[dividends]\nfrequency = { O = 0 }", "dividends"),
        ('[dividends]\nfrequency = { O = "12" }', "dividends"),
        ('[dividends]\nfrequency = { " O" = 12 }', "dividends"),
        ("[dividends]\nyield = 0.01", "dividends"),
        ("[numerics]\nworkers = 0", "numerics"),
        ("[numerics]\nworkers = 64", "numerics"),
        ("[surface]\nrefresh_s = 1.0", "surface"),
        ("[surface]\nmost_helpers = -1", "surface"),
        ("[surface]\ncore_strikes = 2", "surface"),
        ("[surface]\nwing_deviations = 12.0", "surface"),
        ("[surface]\nput_deviations = 0.5", "surface"),
        ("[surface]\nmax_rmse_share = 0.0", "surface"),
    ],
)
def test_the_sections_of_the_surface_package_refuse(
    tmp_path: Path, text: str, section: str
) -> None:
    with pytest.raises(ConfigError, match=section):
        load_config(write(tmp_path, VALID.format(address="127.0.0.1") + text))


def test_the_sweeps_share_holds_a_batch_and_its_removal(tmp_path: Path) -> None:
    """WP-1.7R, part 1b (the review of 2026-12-14): a share below 0.0125, which holds no chunk
    of the change budget, loaded, and then every sweep of the open interest failed with a trace
    in the log. The least share that loads holds a batch and its removal in a minute, and a
    chunk at the least: a batch that waits for its share then waits a minute at most."""
    base = VALID.format(address="127.0.0.1")

    def interest(text: str, more: str = "") -> Config:
        return load_config(write(tmp_path, base + "[interest]\n" + text + more))

    with pytest.raises(ConfigError, match=r"interest\.change_share.*400 changes"):
        interest("change_share = 0.01\n")  # 80 changes of 8,000: not a chunk
    with pytest.raises(ConfigError, match=r"interest\.change_share"):
        interest("change_share = 0.0125\n")  # a chunk, and not a batch of 200 with its removal
    least = interest("change_share = 0.05\n")
    assert least.interest.change_share * least.subscriptions.change_budget == 2 * 200
    # A small batch: a chunk at the least.
    with pytest.raises(ConfigError, match=r"interest\.change_share.*100 changes"):
        interest("batch = 10\nchange_share = 0.01\n")
    assert interest("batch = 10\nchange_share = 0.0125\n").interest.batch == 10
    # A larger batch, or a smaller change budget, asks for a larger share.
    with pytest.raises(ConfigError, match=r"interest\.change_share.*4,000 changes"):
        interest("batch = 2000\nchange_share = 0.4\n")
    assert interest("batch = 2000\n").interest.change_share == 0.5  # 4,000 of 8,000
    short = "[subscriptions]\nchanges_per_minute = 2700\n"
    with pytest.raises(ConfigError, match=r"interest\.change_share.*400 changes"):
        interest("change_share = 0.5\n", short)  # half of 700
    assert interest("change_share = 0.6\n", short).subscriptions.change_budget == 700


def test_a_chunk_of_the_configuration_is_the_pacers() -> None:
    from s3t.broker.limits import ChangePacer
    from s3t.config import CHUNK

    assert ChangePacer().burst == CHUNK
