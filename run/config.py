import datetime
import sys
import types

from abc import ABC
from abc import abstractmethod

from utils import _resolve

from lido import LIDOWeightBalanceMessage

class Source(ABC):
    """
    Produce messages from something.
    """

    @abstractmethod
    def itermessages(self):
        """
        Should generate iterable of load plan messages to extract from.
        """
        raise NotImplementedError


class Output(ABC):
    """
    Writes LIDO message to something.
    """

    @abstractmethod
    def write(self, lido_message):
        """
        Write the message. Raise for failure.
        """
        raise NotImplementedError


class MessageFilter(ABC):
    """
    Decide if email message should be processed.
    """

    @abstractmethod
    def filter(self, message):
        """
        Return True to process message.
        """
        raise NotImplementedError


class MessageArchive(ABC):
    """
    Save a message so that it can be ignored next run.
    """

    @abstractmethod
    def hash_message(self, payload):
        raise NotImplementedError

    @abstractmethod
    def save(self, message):
        raise NotImplementedError


class FakeMessage:

    def __init__(self, subject, date, text):
        self.subject = subject
        self.date = date
        self.text = text


class GlobSource(Source):

    def __init__(self, pathname):
        self.pathname = pathname

    def __repr__(self):
        return f'{self.__class__.__name__}(pathname={self.pathname})'

    def iterfilenames(self):
        from glob import glob
        for fn in glob(self.pathname):
            yield fn

    def itermessages(self):
        import datetime
        import os
        for fn in self.iterfilenames():
            with open(fn) as fp:
                stat = os.stat(fn)
                date = datetime.datetime.fromtimestamp(stat.st_mtime)
                fakemsg = FakeMessage(fn, date, fp.read())
                yield fakemsg


class PickleSource(Source):
    """
    Email messages from pickle file that is simply a list of email messages.
    """

    def __init__(self, pathname):
        self.pathname = pathname

    def __repr__(self):
        return f'{self.__class__.__name__}(pathname={self.pathname})'

    def itermessages(self):
        import pickle
        with open(self.pathname, 'rb') as pickle_fp:
            messages = pickle.load(pickle_fp)
            for msg in messages:
                yield msg


class PickleGlobSource(GlobSource):

    def itermessages(self):
        import pickle
        for fn in self.iterfilenames():
            with open(fn, 'rb') as fp:
                messages = pickle.load(fp)
                if not isinstance(messages, (list, tuple, set)):
                    messages = [messages]
                for message in messages:
                    message._filename = fn
                    yield message


class IMAPMailBoxSource(Source):
    """
    Loadplan messages from email mailbox.
    """

    def __init__(self, host, username, password,
            fetch_criteria=None,
            fetch_limit=None,
            reverse = True,
        ):
        self.host = host
        self.username = username
        self.password = password
        self.fetch_criteria = fetch_criteria
        self.fetch_limit = fetch_limit
        self.reverse = reverse

    def __repr__(self):
        return f'{self.__class__.__name__}(host={self.host}, username={self.username})'

    def itermessages(self):
        from imap_tools import MailBox
        with MailBox(self.host) as mailbox:
            mailbox.login(self.username, self.password)
            messages = mailbox.fetch(
                    self.fetch_criteria,
                    limit = self.fetch_limit,
                    mark_seen = False,
                    reverse = self.reverse)
            yield from messages


class GraphSource(Source):

    def __init__(
        self,
        *, # keyword arguments only
        client_id,
        secret,
        authority,
        scopes,
        username,
        password,
        endpoint,
        schema = None,
    ):
        self.client_id = client_id
        self.secret = secret
        self.authority = authority
        self.scopes = scopes
        self.username = username
        self.password = password
        self.endpoint = endpoint
        self.schema = schema

    def __repr__(self):
        return f'{self.__class__.__name__}(username={self.username})'

    def itermessages(self):
        import logging
        import msal
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        logger = logging.getLogger('run')

        retry = Retry(
            total=5,
            connect=5,
            read=5,
            status=5,
            backoff_factor=1,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods={'GET'},
            respect_retry_after_header=True,
        )

        with requests.Session() as session:
            session.mount(
                'https://',
                HTTPAdapter(max_retries=retry),
            )

            app = msal.ConfidentialClientApplication(
                client_id = self.client_id,
                authority = self.authority,
                client_credential = self.secret,
            )

            logger.info('connecting to %s inbox', self.username)

            try:
                token_result = app.acquire_token_by_username_password(
                    self.username, self.password, scopes=self.scopes,
                )
                if 'access_token' not in token_result:
                    raise KeyError(f'access_token missing from {token_result=}')
                access_token = token_result['access_token']
            except Exception:
                logger.exception(
                    'An error occurred connecting to %s',
                    self.username,
                )
                raise

            headers = {'Authorization': f'Bearer {access_token}'}
            endpoint = self.endpoint

            while True:
                response = session.get(
                    endpoint,
                    headers=headers,
                    timeout=(10, 60),
                )
                response.raise_for_status()
                data = response.json()
                messages = data['value']

                if self.schema:
                    messages = self.schema.load(messages, many=True)

                yield from messages

                if '@odata.nextLink' not in data:
                    break

                endpoint = data['@odata.nextLink']


class MultipleMailBoxSource(Source):
    """
    Loadplan messages from multiple mailboxes.
    """

    def __init__(self, sources):
        """
        :param sources: container of MailBoxSource objects
        """
        self.sources = sources

    def __repr__(self):
        return ', '.join(map(repr, self.sources))

    def itermessages(self):
        for source in self.sources:
            yield from source.itermessages()


class PassMessageFilter(MessageFilter):
    """
    Always true message filter.
    """

    def __repr__(self):
        return f'{self.__class__.__name__}()'

    def filter(self, message):
        """
        Return True to process message. This always returns True.
        """
        return True


class HashGraphMixin:

    def hash_message(self, message):
        # quick and dirty fix for hashing only the subject line of emails
        import hashlib
        import json
        message_data = message.dict_for_json()
        payload = json.dumps(message_data, sort_keys=True)
        sha1 = hashlib.sha1(bytes(payload, 'utf8'))
        return sha1


class SHA1HexArchiveFilter(MessageFilter):
    """
    Filter out SHA1 hex digests that exist in a file.
    """

    def __init__(self, path):
        self.path = path

    def __repr__(self):
        return f'{self.__class__.__name__}(path={self.path})'

    def filter(self, hexdigest):
        from pathlib import Path
        if not Path(self.path).exists():
            return True
        with open(self.path) as archive_file:
            saved = archive_file.read().splitlines()
            return hexdigest not in saved


class ArchiveMessageFilter(MessageFilter):
    """
    Check archive file of IMAP message hashes as way of avoiding reading the
    same message again.
    """

    def __init__(self, archive, subject=None):
        self.archive = archive
        self.subject = subject

    def __repr__(self):
        return f'{self.__class__.__name__}(archive={self.archive}, subject={self.subject})'

    def filter(self, message):
        """
        Returns True if message does not exist in archive.
        """
        import hashlib

        from pathlib import Path

        subject = self.subject
        if subject is None:
            subject = lambda s: True

        path = Path(self.archive)
        if not path.exists():
            return True
        else:
            with open(self.archive) as archive_file:
                archived = set(line.strip() for line in archive_file.readlines())
                sha1 = hashlib.sha1(bytes(message.obj))
                not_in_archive = sha1.hexdigest() not in archived
                return not_in_archive and subject(message.subject)


class GraphArchiveMessageFilter(
    MessageFilter,
    HashGraphMixin,
):

    def __init__(self, archive, subject=None):
        self.archive = archive
        self.subject = subject
        # Set to avoid reading/writing to archive until necessary.
        self.archived = None

    def __repr__(self):
        return f'{self.__class__.__name__}(archive={self.archive}, subject={self.subject})'

    def save(self, message):
        sha1 = self.hash_message(message)
        self.write(sha1.hexdigest() + '\n')

    def save(self, message):
        sha1 = self.hash_message(message).hexdigest()
        with open(self.archive, 'a') as archive_file:
            archive_file.write(sha1 + '\n')

        if self.archived is not None:
            self.archived.add(sha1)

    def filter(self, message):
        """
        Returns True if message does not exist in archive.
        """
        from pathlib import Path

        if self.archived is None:
            path = Path(self.archive)
            if not path.exists():
                self.archived = set()
            else:
                with open(self.archive) as archive_file:
                    self.archived = set(line.strip() for line in archive_file.readlines())

        subject = self.subject
        if subject is None:
            subject = lambda s: True

        sha1 = self.hash_message(message)
        not_in_archive = sha1.hexdigest() not in self.archived
        return not_in_archive and subject(message.subject)


class StreamOutput(Output):

    def __init__(self, stream=None):
        if stream is None:
            stream = sys.stderr
        self.stream = stream

    def __repr__(self):
        return f'{self.__class__.__name__}(stream={self.stream})'

    def write(self, lido_message):
        import logging
        logger = logging.getLogger('run.config.StreamOutput')
        self.stream.write(str(lido_message))
        logger.debug('output: %s', self.stream)


class NullOutput(Output):

    def __init__(self, pathfmt, mode='w', preprocessor=str):
        """
        :param pathfmt: format string, lidomsg=LIDOWeightBalanceMessage instance.
        """
        self.pathfmt = pathfmt
        self.mode = mode
        self.preprocessor = preprocessor

    def __repr__(self):
        return f'{self.__class__.__name__}(pathfmt={self.pathfmt}, mode={self.mode}, preprocessor={self.preprocessor})'

    def get_path(self, lido_message):
        context = dict(
            lidomsg = lido_message,
            now = datetime.datetime.now(),
        )
        path = self.pathfmt.format(**context)
        return path

    def write(self, lido_message):
        pass


class FileOutput(Output):
    """
    Write LIDO message string to file.
    """

    def __init__(self, pathfmt, mode='w', preprocessor=str):
        """
        :param pathfmt: format string, lidomsg=LIDOWeightBalanceMessage instance.
        """
        self.pathfmt = pathfmt
        self.mode = mode
        self.preprocessor = preprocessor

    def __repr__(self):
        return f'{self.__class__.__name__}(pathfmt={self.pathfmt}, mode={self.mode}, preprocessor={self.preprocessor})'

    def write(self, lido_message):
        import logging
        logger = logging.getLogger('run.config.FileOutput')
        try:
            context = dict(
                lidomsg = lido_message,
                now = datetime.datetime.now(),
            )
        except TypeError:
            # Did my best to not call this with invalid argument but it's still
            # raising and I'm absolutely sick of it.
            pass
        else:
            path = self.pathfmt.format(**context)
            with open(path, self.mode) as fp:
                fp.write(self.preprocessor(lido_message))
            logger.debug('output: %s', path)
            return path


class PassMessageArchive(MessageArchive):
    """
    Empty do-nothing archiver to meet spec.
    """

    def hash_message(self, payload):
        pass

    def save(self, message):
        pass


class FileSystemArchive(MessageArchive):
    """
    Partial implementation of MessageArchive for appending the hashed payload
    to a file.
    """

    def __init__(self, path):
        self.path = path

    def __repr__(self):
        return f'{self.__class__.__name__}(path={self.path})'

    def write(self, payload):
        import logging
        logger = logging.getLogger('run.config.FileOutput')
        with open(self.path, 'a') as archive_file:
            archive_file.write(payload)
        logger.debug('output: %s', self.path)


class SHA1MessageArchive(FileSystemArchive):
    """
    Archive an IMAP email message as SHA1 in a file.
    """

    def hash_message(self, payload):
        import hashlib
        sha1 = hashlib.sha1(bytes(payload))
        hashed_payload = sha1.hexdigest() + '\n'
        return hashed_payload

    def save(self, message):
        """
        Save the SHA1 hashed bytes of email message to line-based file.
        :param message: imap_tools.message.MailMessage object.
        """
        hashed_payload = self.hash_message(message.obj)
        self.write(hashed_payload)


class SHA1GraphMessageArchive(
    # order is important for ABC
    HashGraphMixin,
    FileSystemArchive,
):
    """
    Save SHA1 hashed JSON string of Microsoft Graph messages per line in a file.
    """

    def save(self, message):
        sha1 = self.hash_message(message)
        self.write(sha1.hexdigest() + '\n')


class PassSHA1GraphMessageArchive(
    SHA1GraphMessageArchive
):
    """
    Same as SHA1GraphMessageArchive without writes.
    """

    def write(self, hashed_payload):
        # not part of the interface for this subclass?
        pass

    def save(self, message):
        message.hashed = self.hash_message(message)


class RunConfig:

    def __init__(
        self,
        source,
        message_processor,
        schema_class,
        message_filter,
        output,
        message_archive,
        message_class = LIDOWeightBalanceMessage,
        raise_exc = False,
        airline_mapping = None,
    ):
        """
        :param source: 
            Object with itermessages func to produce messages from some source.
        :param message_filter: 
            Object with filter method to boolean to keep (True) or discard
            (False) messages from source.
        :param message_processor: 
            Callable to extract data from messages.
        :param schema_class:
            Load load plan data from the data extractor message_processor.
        :param output: 
            Object with write method to produce some kind of output.
        :param message_archive: 
            Object with save method to mark a message successfully processed.
            The source object should use this to avoid duplicates.
        :param message_class: 
            Class or other callable to make lido message for
            output.write(lido_message).
        :param raise_exc = False:
            Let ExtractError, MarshmallowError, and ExtradataError exception
            raise, instead of just logging.
        :param airline_mapping:
            Override extradata.aircraftregistration mapping.
        """
        self.source = source
        self.schema_class = schema_class
        self.message_filter = message_filter
        self.message_processor = message_processor
        self.output = output
        self.message_archive = message_archive
        self.message_class = message_class
        self.raise_exc = raise_exc
        self.airline_mapping = airline_mapping

    def __repr__(self):
        objects = [
            self.source,
            self.schema_class,
            self.message_filter,
            self.message_processor,
            self.output,
            self.message_archive,
            self.message_class,
            self.raise_exc,
        ]
        return ''.join(map(repr, objects))


def pyfile_config(path):
    """
    Return dict config from python file.

    :param path: path to python file.
    """
    module = types.ModuleType("config")
    module.__file__ = path
    with open(path, mode="rb") as config_file:
        exec(compile(config_file.read(), path, "exec"), module.__dict__)

    config_kwargs = {}
    for key in dir(module):
        if key.isupper():
            config_kwargs[key.lower()] = getattr(module, key)

    return RunConfig(**config_kwargs)
