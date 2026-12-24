/// Centralized Phosphor icon registry for Sona (`lib/ui/theme/`).
///
/// Weight grammar:
/// - Inactive navigation tabs & utility controls: `PhosphorIconsRegular.*`
/// - Active navigation tabs, active toggle states (liked, disliked, pinned,
///   downloaded, lyrics/queue active), and primary transport: `PhosphorIconsFill.*`
/// - High-legibility small micro-glyphs (`+`, `⋮`): `PhosphorIconsBold.*`
///
/// Ownership: `lib/ui/theme/`. NEVER imports `lib/core/`.
library;

import 'package:material_ui/material_ui.dart';
import 'package:phosphoricons_flutter/phosphoricons_flutter.dart';

abstract final class SonaIcons {
  // ── Sidebar & Primary Navigation ──────────────────────────────────────────
  static const IconData home = PhosphorIconsRegular.house;
  static const IconData homeActive = PhosphorIconsFill.house;

  static const IconData explore = PhosphorIconsRegular.compass;
  static const IconData exploreActive = PhosphorIconsFill.compass;

  static const IconData library = PhosphorIconsRegular.books;
  static const IconData libraryActive = PhosphorIconsFill.books;

  static const IconData downloads = PhosphorIconsRegular.arrowCircleDown;
  static const IconData downloadsActive = PhosphorIconsFill.arrowCircleDown;

  static const IconData analytics = PhosphorIconsRegular.chartBar;
  static const IconData analyticsActive = PhosphorIconsFill.chartBar;

  static const IconData settings = PhosphorIconsRegular.slidersHorizontal;
  static const IconData settingsActive = PhosphorIconsFill.slidersHorizontal;

  static const IconData newPlaylist = PhosphorIconsBold.plus;
  static const IconData sidebarToggle = PhosphorIconsRegular.list;

  static const IconData pin = PhosphorIconsRegular.pushPin;
  static const IconData pinActive = PhosphorIconsFill.pushPin;

  // ── Top Bar & Navigation Controls ─────────────────────────────────────────
  static const IconData back = PhosphorIconsRegular.caretLeft;
  static const IconData forward = PhosphorIconsRegular.caretRight;
  static const IconData arrowLeft = PhosphorIconsRegular.arrowLeft;
  static const IconData arrowRight = PhosphorIconsRegular.arrowRight;
  static const IconData search = PhosphorIconsRegular.magnifyingGlass;
  static const IconData refresh = PhosphorIconsRegular.arrowsClockwise;
  static const IconData close = PhosphorIconsRegular.x;
  static const IconData account = PhosphorIconsRegular.userCircle;
  static const IconData signIn = PhosphorIconsRegular.signIn;
  static const IconData signOut = PhosphorIconsRegular.signOut;
  static const IconData history = PhosphorIconsRegular.clockCounterClockwise;

  // ── Transport & Player Bar ────────────────────────────────────────────────
  static const IconData play = PhosphorIconsFill.play;
  static const IconData pause = PhosphorIconsFill.pause;
  static const IconData previous = PhosphorIconsFill.skipBack;
  static const IconData next = PhosphorIconsFill.skipForward;

  static const IconData heart = PhosphorIconsRegular.heart;
  static const IconData heartActive = PhosphorIconsFill.heart;
  static const IconData like = PhosphorIconsRegular.thumbsUp;
  static const IconData likeActive = PhosphorIconsFill.thumbsUp;

  static const IconData dislike = PhosphorIconsRegular.thumbsDown;
  static const IconData dislikeActive = PhosphorIconsFill.thumbsDown;

  static const IconData addToPlaylist = PhosphorIconsRegular.plusCircle;
  static const IconData lyrics = PhosphorIconsRegular.quotes;
  static const IconData lyricsActive = PhosphorIconsFill.quotes;

  static const IconData queue = PhosphorIconsRegular.queue;
  static const IconData queueActive = PhosphorIconsFill.queue;

  static const IconData volumeHigh = PhosphorIconsRegular.speakerHigh;
  static const IconData volumeLow = PhosphorIconsRegular.speakerLow;
  static const IconData volumeNone = PhosphorIconsRegular.speakerNone;
  static const IconData volumeMuted = PhosphorIconsRegular.speakerSlash;

  static const IconData repeat = PhosphorIconsRegular.repeat;
  static const IconData repeatActive = PhosphorIconsFill.repeat;
  static const IconData repeatOne = PhosphorIconsFill.repeatOnce;

  static const IconData shuffle = PhosphorIconsRegular.shuffle;
  static const IconData shuffleActive = PhosphorIconsFill.shuffle;

  static const IconData expandUp = PhosphorIconsRegular.caretUp;
  static const IconData collapseDown = PhosphorIconsRegular.caretDown;
  static const IconData exitFullscreen = PhosphorIconsRegular.arrowsInSimple;

  static const IconData songMode = PhosphorIconsRegular.musicNote;
  static const IconData songModeActive = PhosphorIconsFill.musicNote;
  static const IconData videoMode = PhosphorIconsRegular.filmStrip;
  static const IconData videoModeActive = PhosphorIconsFill.filmStrip;

  static const IconData more = PhosphorIconsBold.dotsThreeVertical;
  static const IconData dragHandle = PhosphorIconsRegular.dotsSixVertical;

  // ── Actions, Status & Entity Placeholders ─────────────────────────────────
  static const IconData musicNote = PhosphorIconsRegular.musicNoteSimple;
  static const IconData album = PhosphorIconsRegular.vinylRecord;
  static const IconData artist = PhosphorIconsRegular.user;
  static const IconData artistActive = PhosphorIconsFill.user;
  static const IconData playlist = PhosphorIconsRegular.playlist;
  static const IconData playNext = PhosphorIconsRegular.playCircle;

  static const IconData download = PhosphorIconsRegular.downloadSimple;
  static const IconData downloaded = PhosphorIconsFill.checkCircle;
  static const IconData checkCircle = PhosphorIconsRegular.checkCircle;
  static const IconData checkCircleFill = PhosphorIconsFill.checkCircle;
  static const IconData check = PhosphorIconsBold.check;

  static const IconData trash = PhosphorIconsRegular.trash;
  static const IconData removeCircle = PhosphorIconsRegular.minusCircle;
  static const IconData warning = PhosphorIconsRegular.warningCircle;
  static const IconData equalizer = PhosphorIconsRegular.faders;
  static const IconData folder = PhosphorIconsRegular.folderSimple;
  static const IconData externalLink = PhosphorIconsRegular.arrowSquareOut;
  static const IconData link = PhosphorIconsRegular.link;
  static const IconData copy = PhosphorIconsRegular.copy;

  static const IconData radio = PhosphorIconsRegular.broadcast;
  static const IconData sparkle = PhosphorIconsRegular.sparkle;
  static const IconData headphones = PhosphorIconsRegular.headphones;
  static const IconData flame = PhosphorIconsRegular.flame;
  static const IconData clock = PhosphorIconsRegular.clock;
  static const IconData storage = PhosphorIconsRegular.hardDrives;
  static const IconData offline = PhosphorIconsRegular.wifiSlash;
  static const IconData cloudOff = PhosphorIconsRegular.cloudSlash;
  static const IconData cloudDone = PhosphorIconsFill.cloudCheck;
  static const IconData key = PhosphorIconsRegular.key;
  static const IconData monitor = PhosphorIconsRegular.monitor;
  static const IconData image = PhosphorIconsRegular.image;
  static const IconData centerFocus = PhosphorIconsRegular.crosshair;
  static const IconData video = PhosphorIconsRegular.video;
  static const IconData feedback = PhosphorIconsRegular.chatTeardropText;
  static const IconData palette = PhosphorIconsRegular.palette;
}
