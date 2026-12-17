class EmailLike:

    def __init__(self, from_, to, subject, date, body, attachments):
        self.from_ = from_
        self.to = to
        self.subject = subject
        self.date = date
        self.body = body
        self.attachments = attachments

    def dict_for_json(self):
        return dict(
            from_ = self.from_,
            to = self.to,
            subject = self.subject,
            date = self.date.isoformat(),
            body = self.body,
            # some attachments are pdf, ignore their encoding errors
            attachments = [a.payload.decode("utf8", "ignore") for a in self.attachments],
        )
